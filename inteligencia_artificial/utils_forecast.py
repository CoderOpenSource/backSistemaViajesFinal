# inteligencia_artificial/utils_forecast.py
import json
import re
from collections import defaultdict
from datetime import timedelta

import pandas as pd
from django.conf import settings
from django.db.models import Count
from django.utils import timezone

from .forecast_baseline import train_and_save_baseline, load_and_forecast
from operaciones.models import Departure
from ventas.models import Ticket


# ======================================================
# DEBUG SWITCH
# ======================================================
def _dbg(*args):
    """
    Actívalo con settings.AI_FORECAST_DEBUG = True
    """
    try:
        if getattr(settings, "AI_FORECAST_DEBUG", False):
            print("[AI_FORECAST_DEBUG]", *args)
    except Exception:
        pass


# ======================================================
#  SOLUCIÓN RÁPIDA #2: Normalización / Aliases de rutas
# ======================================================
def _strip_via(route_name: str) -> str:
    # Quita: " (via ...)" al final
    return re.sub(r"\s*\(via.*\)\s*$", "", (route_name or "").strip(), flags=re.IGNORECASE)


def _parse_endpoints(route_name: str):
    s = _strip_via(route_name)
    if "→" in s:
        a, b = [x.strip() for x in s.split("→", 1)]
        return a, b
    if "->" in s:
        a, b = [x.strip() for x in s.split("->", 1)]
        return a, b
    return None, None


def _node_to_city(token: str) -> str:
    """
    Convierte 'SCZ-05' a una etiqueta del modelo usando settings.AI_FORECAST_NODE_MAP.
    Si no hay mapping, cae al prefijo (SCZ, LPZ, CBB, etc) si existe.
    """
    token = (token or "").strip()
    node = token.split()[0] if token else ""

    node_map = getattr(settings, "AI_FORECAST_NODE_MAP", {}) or {}
    if node in node_map:
        return str(node_map[node]).strip()

    m = re.match(r"([A-Z]{3,4})", node)
    return m.group(1) if m else node


def _dedup_keep_order(items):
    seen = set()
    out = []
    for x in items:
        if not x:
            continue
        if x in seen:
            continue
        seen.add(x)
        out.append(x)
    return out


def _candidate_route_keys(route_name: str):
    """
    Genera candidatos de key de ruta en orden de prioridad:
    1) Alias manual exacto (AI_FORECAST_ROUTE_ALIASES)
    2) Nombre tal cual
    3) Nombre sin (via ...)
    4) Derivado city-pair: SCZ-01 → SCZ-05 => SCZ-MON (si AI_FORECAST_NODE_MAP)
    """
    r0 = (route_name or "").strip()
    r1 = _strip_via(r0)

    aliases = getattr(settings, "AI_FORECAST_ROUTE_ALIASES", {}) or {}

    candidates = []
    # 1) aliases
    if r0 in aliases:
        candidates.append(str(aliases[r0]).strip())
    if r1 in aliases:
        candidates.append(str(aliases[r1]).strip())

    # 2) directos
    candidates.append(r0)
    if r1 != r0:
        candidates.append(r1)

    # 3) derivado (city-pair)
    a, b = _parse_endpoints(r0)
    if a and b:
        ca, cb = _node_to_city(a), _node_to_city(b)
        if ca and cb:
            candidates.append(f"{ca}-{cb}")

    return _dedup_keep_order(candidates)


def _resolve_model_route_key(route_name: str, model_routes: dict):
    """
    Devuelve (model_key_encontrada_o_None, candidatos_probados)
    """
    candidates = _candidate_route_keys(route_name)
    for c in candidates:
        if c in model_routes:
            return c, candidates
    return None, candidates


# ======================================================
# Train & baseline (como ya tenías)
# ======================================================
def train_from_ai_data(
    filename: str = "demo_bus_occupancy.csv",
    model_name: str = "forecast_baseline_v1.json",
) -> str:
    dataset_path = str(settings.AI_DATA_DIR / filename)
    models_dir = str(settings.AI_MODELS_DIR)
    return train_and_save_baseline(
        dataset_path=dataset_path,
        models_dir=models_dir,
        model_name=model_name,
    )


def predict_next_days(model_name: str = "forecast_baseline_v1.json", days: int = 14) -> pd.DataFrame:
    model_path = str(settings.AI_MODELS_DIR / model_name)
    return load_and_forecast(model_path, horizon_days=days)


# ======================================================
# CSV fallback (construir parámetros por ruta)
# ======================================================
def _read_csv_dataset(filename: str = "demo_bus_occupancy.csv") -> pd.DataFrame:
    path = settings.AI_DATA_DIR / filename
    try:
        df = pd.read_csv(path)
    except Exception as e:
        _dbg("CSV read error:", str(path), repr(e))
        return pd.DataFrame(columns=["route", "date", "tickets", "capacity"])

    # normaliza columnas mínimas
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
    else:
        # sin fecha, no sirve
        _dbg("CSV missing 'date' column")
        return pd.DataFrame(columns=["route", "date", "tickets", "capacity"])

    if "tickets" not in df.columns:
        if "occupied_seats" in df.columns:
            df["tickets"] = df["occupied_seats"].astype(int)
        else:
            _dbg("CSV missing 'tickets' and 'occupied_seats'")
            df["tickets"] = 0

    if "capacity" in df.columns:
        df["capacity"] = df["capacity"].astype(int)

    if "route" not in df.columns:
        _dbg("CSV missing 'route' column")
        df["route"] = ""

    df["route"] = df["route"].astype(str).str.strip()
    return df


def _build_params_from_route_df(df_route: pd.DataFrame) -> dict:
    df_route = df_route.sort_values("date").reset_index(drop=True)

    cap = int(df_route["capacity"].median()) if "capacity" in df_route.columns else 44
    y = df_route["tickets"].astype(float)

    ma7 = y.rolling(7, min_periods=1).mean()
    ma28 = y.rolling(28, min_periods=7).mean()
    ma7_base = float(ma7.iloc[-1])

    last28 = float(ma28.iloc[-1]) if pd.notna(ma28.iloc[-1]) and ma28.iloc[-1] > 0 else None
    trend = float(ma7_base / last28) if last28 else 1.0

    df_route["weekday"] = df_route["date"].dt.weekday
    weekly_means_series = (
        df_route.groupby("weekday")["tickets"].mean().reindex(range(7)).fillna(ma7_base)
    )
    weekly_means = [float(x) for x in weekly_means_series.tolist()]
    weekly_global_mean = float(df_route["tickets"].mean())

    last_date = df_route["date"].max().date().isoformat()

    return {
        "capacity": cap,
        "ma7_base": ma7_base,
        "weekly_means": weekly_means,
        "weekly_global_mean": weekly_global_mean,
        "trend": trend,
        "last_date": last_date,
    }


def _params_from_csv(route_name: str, filename: str = "demo_bus_occupancy.csv") -> dict | None:
    df = _read_csv_dataset(filename)
    if df.empty:
        return None

    # intenta con candidatos (alias / sin via / derivado)
    candidates = _candidate_route_keys(route_name)
    routes_set = set(df["route"].astype(str).str.strip().unique().tolist())

    chosen = None
    for c in candidates:
        if c in routes_set:
            chosen = c
            break

    if not chosen:
        return None

    df_r = df[df["route"].astype(str).str.strip() == chosen.strip()]
    if df_r.empty:
        return None

    _dbg("CSV matched route:", route_name, "->", chosen)
    return _build_params_from_route_df(df_r)


# ======================================================
# Helpers con datos reales (DB)
# ======================================================
def _recent_route_series(route_name: str, days: int = 60) -> pd.DataFrame:
    end = timezone.localdate()
    start = end - timedelta(days=days)

    qs = (
        Ticket.objects.filter(
            departure__route__name=route_name,
            status=Ticket.STATUS_PAID,
            departure__scheduled_departure_at__date__gte=start,
            departure__scheduled_departure_at__date__lte=end,
        )
        .values("departure__scheduled_departure_at__date")
        .annotate(n=Count("id"))
        .order_by("departure__scheduled_departure_at__date")
    )

    rows = [{"date": r["departure__scheduled_departure_at__date"], "tickets": int(r["n"])} for r in qs]
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["date", "tickets"])
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").reset_index(drop=True)


def _capacity_from_db(route_name: str, days: int = 60, fallback: int = 44) -> int:
    end = timezone.now()
    start = end - timedelta(days=days)

    dep_qs = (
        Departure.objects.filter(
            route__name=route_name,
            scheduled_departure_at__gte=start,
            scheduled_departure_at__lte=end,
        )
        .select_related("bus")
        .only("capacity_snapshot", "bus__capacity")
    )

    caps = []
    for d in dep_qs:
        caps.append(d.capacity_snapshot or (d.bus.capacity if d.bus_id else None))

    caps = [c for c in caps if c]
    if not caps:
        return fallback

    caps.sort()
    mid = len(caps) // 2
    return int(caps[mid] if len(caps) % 2 else (caps[mid - 1] + caps[mid]) // 2)


def _recalibrate_with_db(route_name: str, p_from_json: dict) -> dict:
    params = dict(p_from_json)

    # capacidad desde DB (fallback = JSON)
    params["capacity"] = _capacity_from_db(
        route_name, days=60, fallback=int(p_from_json.get("capacity", 44))
    )

    # base y tendencia desde tickets pagados
    df_recent = _recent_route_series(route_name, days=60)
    if not df_recent.empty:
        y = df_recent["tickets"].astype(float)
        ma7 = y.rolling(7, min_periods=1).mean()
        params["ma7_base"] = float(ma7.iloc[-1])

        ma28 = y.rolling(28, min_periods=7).mean()
        last28 = float(ma28.iloc[-1]) if pd.notna(ma28.iloc[-1]) and ma28.iloc[-1] > 0 else None
        params["trend"] = float(ma7.iloc[-1] / last28) if last28 else 1.0

    return params


# ======================================================
# Predicción baseline JSON (sin recalibrar)
# ======================================================
def predict_route_for_dates(route: str, dates, model_name: str = "forecast_baseline_v1.json") -> pd.DataFrame:
    model_path = settings.AI_MODELS_DIR / model_name
    with open(model_path, "r", encoding="utf-8") as f:
        model = json.load(f)

    routes_dict = model.get("routes", {})
    model_key, tried = _resolve_model_route_key(route, routes_dict)

    _dbg("predict_route_for_dates() route=", route, "model_key=", model_key, "tried=", tried[:8])

    if not model_key:
        raise ValueError(f"No hay parámetros guardados para la ruta: {route}")

    p = routes_dict[model_key]
    cap = int(p["capacity"])
    base = float(p["ma7_base"])
    weekly_means = p["weekly_means"]
    weekly_global = float(p["weekly_global_mean"])
    trend = float(p["trend"])
    last_date = pd.to_datetime(p["last_date"])

    ds = pd.to_datetime(pd.Series(dates))
    rows = []
    for dt in ds:
        days_ahead = (dt - last_date).days
        season_adj = weekly_means[int(dt.weekday())] - weekly_global
        yhat = base + season_adj + 0.25 * trend * max(0, days_ahead)
        yhat = int(max(0, min(cap, round(yhat))))
        rows.append({"route": route, "date": dt.date().isoformat(), "yhat": yhat, "capacity": cap})

    return pd.DataFrame(rows)


def forecast_for_departures_qs(departures_qs, model_name: str = "forecast_baseline_v1.json"):
    """
    Predicción baseline (solo JSON) para departures.
    """
    dates_by_route = defaultdict(set)
    for dep in departures_qs:
        day = timezone.localtime(dep.scheduled_departure_at).date().isoformat()
        rcode = dep.route.name.strip()
        dates_by_route[rcode].add(day)

    f_map = {}
    for rcode, dset in dates_by_route.items():
        try:
            df = predict_route_for_dates(route=rcode, dates=sorted(dset), model_name=model_name)
        except ValueError as e:
            _dbg("forecast_for_departures_qs skip route=", rcode, "err=", str(e))
            continue

        for row in df.to_dict(orient="records"):
            f_map[(rcode, row["date"])] = row

    return f_map


# ======================================================
# Predicción REAL: JSON → recalibración DB → CSV fallback
# ======================================================
def predict_route_for_dates_real(
    route: str,
    dates,
    *,
    model_name: str = "forecast_baseline_v1.json",
    csv_filename: str = "demo_bus_occupancy.csv",
) -> pd.DataFrame:
    _dbg("predict_route_for_dates_real() route=", route, "dates_sample=", list(dates)[:5])

    model_path = settings.AI_MODELS_DIR / model_name
    routes_dict = {}
    json_params = None
    model_key = None

    # 1) intenta JSON
    try:
        with open(model_path, "r", encoding="utf-8") as f:
            model = json.load(f)
        routes_dict = model.get("routes", {})
        _dbg("json routes count=", len(routes_dict))

        model_key, tried = _resolve_model_route_key(route, routes_dict)
        _dbg("resolve model_key=", model_key, "tried=", tried[:8])

        if model_key:
            json_params = routes_dict[model_key]

    except Exception as e:
        _dbg("ERROR loading JSON:", repr(e))
        routes_dict = {}
        json_params = None
        model_key = None

    # decide fuente de parámetros
    if json_params:
        _dbg("USING JSON params route=", route, "model_key=", model_key)
        p_json = json_params

        # recalibra con DB usando el nombre REAL de la BD (route original)
        p = _recalibrate_with_db(route, p_json)
        _dbg("recalibrated capacity=", p.get("capacity"), "ma7_base=", p.get("ma7_base"), "trend=", p.get("trend"))

        # mantenemos ancla del entrenamiento del JSON
        last_date_anchor = pd.to_datetime(p_json["last_date"])
        _dbg("anchor last_date (JSON)=", str(last_date_anchor.date()))

    else:
        # 2) intenta CSV
        _dbg("FALLBACK to CSV route=", route, "csv_filename=", csv_filename)
        p_csv = _params_from_csv(route, filename=csv_filename)
        if not p_csv:
            raise ValueError(f"No hay parámetros para la ruta '{route}' ni en JSON ni en CSV.")
        p = p_csv
        last_date_anchor = pd.to_datetime(p_csv["last_date"])
        _dbg("anchor last_date (CSV)=", str(last_date_anchor.date()), "capacity=", p.get("capacity"))

    # 3) predicción
    cap = int(p["capacity"])
    base = float(p["ma7_base"])
    weekly_means = p["weekly_means"]
    weekly_global = float(p["weekly_global_mean"])
    trend = float(p["trend"])
    last_date = last_date_anchor

    ds = pd.to_datetime(pd.Series(dates))
    rows = []
    for dt in ds:
        days_ahead = (dt - last_date).days
        season_adj = weekly_means[int(dt.weekday())] - weekly_global
        yhat_raw = base + season_adj + 0.25 * trend * max(0, days_ahead)
        yhat = int(max(0, min(cap, round(yhat_raw))))
        rows.append({"route": route, "date": dt.date().isoformat(), "yhat": yhat, "capacity": cap})

    _dbg("pred rows=", len(rows))
    return pd.DataFrame(rows)


def forecast_for_departures_real_qs(
    departures_qs,
    *,
    model_name: str = "forecast_baseline_v1.json",
    csv_filename: str = "demo_bus_occupancy.csv",
):
    """
    Recibe un queryset de Departure y devuelve:
      { (route_name, 'YYYY-MM-DD'): {route, date, yhat, capacity}, ... }

    Usa:
      JSON (con normalización/aliases) -> recalibración BD -> CSV fallback
    """
    dates_by_route = defaultdict(set)
    for dep in departures_qs:
        day = timezone.localtime(dep.scheduled_departure_at).date().isoformat()
        rcode = dep.route.name.strip()
        dates_by_route[rcode].add(day)

    f_map = {}
    for rcode, dset in dates_by_route.items():
        try:
            df = predict_route_for_dates_real(
                route=rcode,
                dates=sorted(dset),
                model_name=model_name,
                csv_filename=csv_filename,
            )
        except ValueError as e:
            _dbg("forecast_for_departures_real_qs skip route=", rcode, "err=", str(e))
            continue

        for row in df.to_dict(orient="records"):
            f_map[(rcode, row["date"])] = row

    _dbg("forecast_for_departures_real_qs f_map size=", len(f_map))
    return f_map
