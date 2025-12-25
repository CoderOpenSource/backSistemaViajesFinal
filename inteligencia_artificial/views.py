# inteligencia_artificial/views.py
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from datetime import timedelta

# 👇 usa las funciones que recalibran con datos reales
from .utils_forecast import (
    predict_route_for_dates_real,
    forecast_for_departures_real_qs,
)

from operaciones.models import Departure
def _dbg(*args):
    try:
        from django.conf import settings
        if getattr(settings, "AI_FORECAST_DEBUG", False):
            print("[AI_FORECAST_DEBUG]", *args)
    except Exception:
        pass


class ForecastViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=["get"], url_path="next-days")
    def next_days(self, request):
        """
        Predice ocupación para las salidas programadas en los próximos N días
        usando el modelo entrenado + recalibración con la BD.
        GET /api/inteligencia_artificial/forecast/next-days/?days=14
        """
        try:
            days = int(request.query_params.get("days", 14))
            if days < 1:
                raise ValueError
        except ValueError:
            return Response({"detail": "'days' debe ser un entero >= 1"}, status=400)

        start = timezone.now()
        end = start + timedelta(days=days)

        _dbg("next_days() called")
        _dbg("days=", days)
        _dbg("start(now)=", start, "end=", end, "tz=", str(timezone.get_current_timezone()))

        # Trae las salidas que realmente existen en ese rango
        deps = (
            Departure.objects
            .select_related("route", "bus")
            .filter(
                scheduled_departure_at__gte=start,
                scheduled_departure_at__lt=end
            )
        )

        # IMPORTANTE: count() ejecuta query
        try:
            deps_count = deps.count()
        except Exception as e:
            deps_count = None
            _dbg("ERROR deps.count():", repr(e))

        _dbg("deps_count=", deps_count)

        # muestra 1-5 departures de ejemplo
        try:
            for d in deps[:5]:
                _dbg(
                    "dep sample id=", d.id,
                    "route=", (d.route.name if d.route_id else None),
                    "scheduled=", d.scheduled_departure_at,
                    "local_date=", timezone.localtime(d.scheduled_departure_at).date().isoformat()
                )
        except Exception as e:
            _dbg("ERROR iterating deps sample:", repr(e))

        # Predice por ruta/fecha con datos reales (tickets/capacidad)
        try:
            f_map = forecast_for_departures_real_qs(deps)
            _dbg("f_map size=", len(f_map))
            _dbg("f_map sample keys=", list(f_map.keys())[:10])
        except Exception as e:
            _dbg("ERROR forecast_for_departures_real_qs:", repr(e))
            return Response({"detail": f"Error en forecast: {e}"}, status=500)

        # Respuesta 1 fila por departure (si una ruta/día no está en el modelo, se omite)
        rows = []
        missing = 0

        try:
            for d in deps:
                date_iso = timezone.localtime(d.scheduled_departure_at).date().isoformat()
                route_name = d.route.name.strip() if d.route_id and d.route.name else ""
                key = (route_name, date_iso)

                pred = f_map.get(key)
                if pred:
                    rows.append({
                        "departure_id": d.id,
                        "route": pred["route"],
                        "date": pred["date"],
                        "yhat": pred["yhat"],
                        "capacity": pred["capacity"],
                    })
                else:
                    missing += 1
                    # imprime solo algunos para no spamear
                    if missing <= 10:
                        _dbg("NO PRED for key=", key, "dep_id=", d.id)

        except Exception as e:
            _dbg("ERROR building rows:", repr(e))
            return Response({"detail": f"Error armando respuesta: {e}"}, status=500)

        _dbg("rows_out=", len(rows), "missing_preds=", missing)

        # si te sale vacío, este print te lo deja clarísimo
        if len(rows) == 0:
            _dbg("WARNING: rows is empty. Likely deps_count=0 OR f_map missing routes/keys.")

        return Response(rows, status=200)

    @action(detail=False, methods=["get"], url_path="route")
    def route_forecast(self, request):
        """
        Predice ocupación para una ruta y fechas específicas (YYYY-MM-DD, separadas por coma)
        usando el modelo entrenado + recalibración con la BD.
        GET /api/inteligencia_artificial/forecast/route/?route=SCZ-LPZ&dates=2025-09-10,2025-09-11
        """
        route = (request.query_params.get("route") or "").strip()
        dates = (request.query_params.get("dates") or "").strip()
        if not route or not dates:
            return Response({"detail": "Se requieren 'route' y 'dates'"}, status=400)

        date_list = [d.strip() for d in dates.split(",") if d.strip()]
        if not date_list:
            return Response({"detail": "Lista de 'dates' vacía."}, status=400)

        try:
            df = predict_route_for_dates_real(route, date_list)
        except ValueError as e:
            # ruta no presente en el JSON entrenado
            return Response({"detail": str(e)}, status=404)
        except Exception as e:
            return Response({"detail": f"Error al predecir: {e}"}, status=500)

        return Response(df.to_dict(orient="records"), status=200)
