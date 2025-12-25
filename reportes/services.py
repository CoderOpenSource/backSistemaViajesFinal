# apps/reportes/services.py
from __future__ import annotations

from datetime import date as _date, timedelta
from decimal import Decimal
from typing import Optional, Iterable, List, Dict, Any

from django.db.models import Q, BooleanField, ExpressionWrapper
from django.core.exceptions import ValidationError

# Ajusta este import al nombre real del módulo de tu app de ventas:
# si tu app se llama "ventas" en Python:
from ventas.models import Order, Ticket, TicketAttendance
# si tu app se llama "ventas" en Python, cambia a:
# from ventas.models import Order, Ticket, TicketAttendance

from operaciones.models import Office  # útil para algunos filtros/joins
from pasajeros.models import Passenger, PassengerRelation


# =============================================================================
# Helpers de fecha/edad
# =============================================================================

def _to_date(d) -> _date:
    """Acepta str 'YYYY-MM-DD' o date; devuelve date o levanta ValidationError."""
    if isinstance(d, _date):
        return d
    if not d:
        raise ValidationError("Debe proporcionar una fecha (YYYY-MM-DD).")
    try:
        y, m, dd = map(int, str(d).split("-"))
        return _date(y, m, dd)
    except Exception:
        raise ValidationError("Formato de fecha inválido. Use YYYY-MM-DD.")


def _cutoff_18_years(travel_day: _date) -> _date:
    """Fecha límite para ser menor (<18) el día del viaje."""
    try:
        return travel_day.replace(year=travel_day.year - 18)
    except ValueError:
        # Para 29-feb → 28-feb
        return travel_day - timedelta(days=365 * 18)


# =============================================================================
# Reporte 1) Pasajeros pagantes (por fecha y, opcionalmente, por bus)
# =============================================================================

def rpt_paid_passenger_tickets(date, *, bus_code: str | None = None):
    """
    Devuelve los tickets de pasajeros PAGANTES para la fecha dada (y bus opcional).
    Considera tickets o la orden en estado 'PAID'. Excluye cancelados.
    """
    d = _to_date(date)
    qs = (
        Ticket.objects
        .select_related(
            "pasajeros", "seat", "origin", "destination",
            "departure__bus", "departure__route",
        )
        .filter(departure__scheduled_departure_at__date=d)
        .exclude(status=Ticket.STATUS_CANCELLED)
        .filter(Q(status=Ticket.STATUS_PAID) | Q(order__status=Order.STATUS_PAID))
        .order_by("departure__bus__code", "seat__deck", "seat__number", "created_at")
    )
    if bus_code:
        qs = qs.filter(departure__bus__code=bus_code)
    return qs


# =============================================================================
# Reporte 2) Menores viajantes (con responsable y Nº de Defensoría)
# =============================================================================

def rpt_minor_tickets(
    date,
    *,
    bus_code: str | None = None,
    only_paid: bool = True,
):
    """
    Devuelve tickets de MENORES para la fecha dada (y bus opcional), con joins clave.
    Criterio MENOR el día del viaje:
      A) pasajeros.fecha_nac > (fecha_viaje - 18 años), o
      B) tiene guardian en el ticket, o
      C) tiene defensoria_form_number en el ticket.
    """
    d = _to_date(date)
    cutoff = _cutoff_18_years(d)

    qs = (
        Ticket.objects
        .select_related(
            "pasajeros", "guardian",
            "seat", "origin", "destination",
            "departure__bus", "departure__route",
        )
        .filter(departure__scheduled_departure_at__date=d)
        .exclude(status=Ticket.STATUS_CANCELLED)
        .annotate(
            is_minor_hint=ExpressionWrapper(
                Q(guardian__isnull=False) | Q(defensoria_form_number__isnull=False),
                output_field=BooleanField(),
            )
        )
        .filter(
            Q(passenger__fecha_nac__gt=cutoff) |
            Q(is_minor_hint=True)
        )
        .order_by("departure__bus__code", "seat__deck", "seat__number", "created_at")
    )

    if only_paid:
        qs = qs.filter(Q(status=Ticket.STATUS_PAID) | Q(order__status=Order.STATUS_PAID))

    if bus_code:
        qs = qs.filter(departure__bus__code=bus_code)

    return qs


def build_minor_rows_with_permanent_guardian(tickets_qs) -> List[Dict[str, Any]]:
    """
    Convierte el queryset de menores en filas (dicts) para JSON/PDF/XLSX.
    Si el ticket NO trae guardian, intenta usar PassengerRelation (apoderado permanente).
    """
    rows: List[Dict[str, Any]] = []

    # Prefetch mínimo de relaciones
    menor_ids = [t.passenger_id for t in tickets_qs if not t.guardian_id]
    relations_by_menor: dict[str, list[PassengerRelation]] = {}
    if menor_ids:
        rels = (
            PassengerRelation.objects
            .select_related("apoderado")
            .filter(menor_id__in=menor_ids)
        )
        for r in rels:
            relations_by_menor.setdefault(r.menor_id, []).append(r)

    for t in tickets_qs:
        guardian_full = None
        guardian_rel = t.guardian_relation or ""
        if t.guardian_id:
            guardian_full = str(t.guardian)
        else:
            # Fallback a apoderado permanente si existe alguno
            rels = relations_by_menor.get(t.passenger_id) or []
            if rels:
                r0 = rels[0]
                guardian_full = str(r0.apoderado)
                guardian_rel = r0.parentesco or guardian_rel

        rows.append({
            "departure_datetime": getattr(t.departure, "scheduled_departure_at", None),
            "bus": getattr(getattr(t.departure, "bus", None), "code", None),
            "origin": getattr(t.origin, "code", None),
            "destination": getattr(t.destination, "code", None),
            "deck": getattr(t.seat, "deck", None),
            "seat": getattr(t.seat, "number", None),

            "minor_full_name": str(t.passenger),
            "minor_tipo_doc": getattr(t.passenger, "tipo_doc", None),
            "minor_doc": getattr(t.passenger, "nro_doc", None),

            "guardian_full_name": guardian_full,
            "guardian_relation": guardian_rel,
            "defensoria_form_number": t.defensoria_form_number or "",
        })
    return rows


# =============================================================================
# Reporte 3) Pasajeros NO-SHOW (por fecha y bus opcional)
# =============================================================================

def rpt_no_show_attendances(date, *, bus_code: str | None = None):
    """
    Devuelve asistencias con outcome NO_SHOW para la fecha dada (y bus opcional).
    """
    d = _to_date(date)
    qs = (
        TicketAttendance.objects
        .select_related(
            "ticket__passenger", "ticket__seat",
            "ticket__origin", "ticket__destination",
            "ticket__departure__bus",
        )
        .filter(
            ticket__departure__scheduled_departure_at__date=d,
            outcome=TicketAttendance.OUTCOME_NO_SHOW,
        )
        .order_by("ticket__seat__deck", "ticket__seat__number", "ticket__created_at")
    )
    if bus_code:
        qs = qs.filter(ticket__departure__bus__code=bus_code)
    return qs


# =============================================================================
# Reporte 4) Lista para visado antes de partir (manifiesto)
# =============================================================================

def rpt_boarding_manifest(date, *, bus_code: str | None = None):
    """
    Devuelve TODOS los tickets activos del día (y bus opcional), con attendance si existe.
    Útil para imprimir lista que se visa antes de salir.
    """
    d = _to_date(date)
    qs = (
        Ticket.objects
        .select_related(
            "pasajeros", "seat", "origin", "destination",
            "departure__bus", "departure__route",
            "attendance",
        )
        .filter(departure__scheduled_departure_at__date=d)
        .exclude(status=Ticket.STATUS_CANCELLED)
        .order_by("departure__bus__code", "seat__deck", "seat__number", "created_at")
    )
    if bus_code:
        qs = qs.filter(departure__bus__code=bus_code)
    return qs

# =============================================================================
# Reporte X) Presentes pero NO abordaron (por fecha y bus opcional)
# =============================================================================

from django.db.models import Q

def rpt_present_not_boarded_attendances(date, *, bus_code: str | None = None):
    """
    Devuelve asistencias de pasajeros que SE PRESENTARON pero NO ABORDARON
    para la fecha dada (y bus opcional).

    Criterio robusto:
      - outcome = PRESENT  (estado “oficial”)
      OR (presented_at no nulo y boarded_at nulo)
    Excluye tickets cancelados.
    """
    d = _to_date(date)
    qs = (
        TicketAttendance.objects
        .select_related(
            "ticket__passenger", "ticket__seat",
            "ticket__origin", "ticket__destination",
            "ticket__departure__bus",
        )
        .filter(ticket__departure__scheduled_departure_at__date=d)
        .exclude(ticket__status=Ticket.STATUS_CANCELLED)
        .filter(
            Q(outcome=TicketAttendance.OUTCOME_PRESENT)
            | (Q(presented_at__isnull=False) & Q(boarded_at__isnull=True))
        )
        .order_by("ticket__seat__deck", "ticket__seat__number", "ticket__created_at")
    )
    if bus_code:
        qs = qs.filter(ticket__departure__bus__code=bus_code)
    return qs

# apps/reportes/services.py (agrega esto)
def build_present_not_boarded_rows(qs):
    """
    Convierte el queryset de asistencias en filas planas para PDF/XLSX.
    """
    rows: list[dict] = []
    for a in qs:
        t = a.ticket
        p = t.passenger
        rows.append({
            "pasajeros": f"{p.nombres} {p.apellidos or ''}".strip(),
            "doc": f"{getattr(p, 'tipo_doc', '')} {getattr(p, 'nro_doc', '')}".strip(),
            "seat": getattr(t.seat, "number", t.seat_id),
            "origin": (getattr(t.origin, "name", None) or getattr(t.origin, "code", "") or ""),
            "destination": (getattr(t.destination, "name", None) or getattr(t.destination, "code", "") or ""),
            "presented_at": a.presented_at.strftime("%H:%M") if a.presented_at else "—",
            "boarded_at": a.boarded_at.strftime("%H:%M") if a.boarded_at else "—",  # debería ser "—"
        })
    return rows

# =============================================================================
# Reporte 4) Manifiesto para visado (antes de partir)
# =============================================================================

from typing import Iterable

def rpt_boarding_manifest_by_departure(departure_id: str) -> Iterable[Ticket]:
    """
    Variante por salida específica:
    Devuelve TODOS los tickets activos de una salida (excluye cancelados),
    con pasajeros/seat/origin/destination y attendance (si existe).
    Útil para imprimir el manifiesto de esa salida.
    """
    return (
        Ticket.objects
        .select_related(
            "pasajeros", "seat", "origin", "destination",
            "departure__bus", "departure__route", "attendance",
        )
        .filter(departure_id=departure_id)
        .exclude(status=Ticket.STATUS_CANCELLED)
        .order_by("seat__deck", "seat__number", "created_at")
    )


def build_boarding_manifest_rows(qs: Iterable[Ticket]) -> list[dict]:
    """
    Convierte el queryset del manifiesto (por fecha o por salida) en filas planas
    para PDF/XLSX/impresión. Incluye columnas típicas de visado.
    """
    rows: list[dict] = []

    # Helper para nombre de oficina (prefiere name sobre code)
    def _office_label(office):
        return (getattr(office, "name", None) or getattr(office, "code", "") or "")

    for t in qs:
        p = t.passenger
        att = getattr(t, "attendance", None)

        # Estado de asistencia simple (para visado)
        if att:
            if att.boarded_at:
                attendance_state = "EMBARCÓ"
            elif att.presented_at:
                attendance_state = "PRESENTE"
            else:
                attendance_state = "PENDIENTE"
        else:
            attendance_state = "PENDIENTE"

        rows.append({
            # Datos de la salida/ticket
            "departure_datetime": getattr(t.departure, "scheduled_departure_at", None),
            "bus": getattr(getattr(t.departure, "bus", None), "code", None),

            # Ubicación / asiento
            "deck": getattr(t.seat, "deck", None),
            "seat": getattr(t.seat, "number", t.seat_id),
            "origin": _office_label(t.origin),
            "destination": _office_label(t.destination),

            # Pasajero
            "pasajeros": f"{p.nombres} {p.apellidos or ''}".strip(),
            "doc": f"{getattr(p, 'tipo_doc', '')} {getattr(p, 'nro_doc', '')}".strip(),

            # Asistencia
            "attendance_state": attendance_state,
            "presented_at": att.presented_at.strftime("%H:%M") if getattr(att, "presented_at", None) else "—",
            "boarded_at": att.boarded_at.strftime("%H:%M") if getattr(att, "boarded_at", None) else "—",

            # Campos útiles para visado en papel (el PDF puede dibujar cajas en blanco)
            "visa_check": "",       # espacio para ✓/firma del controlador
            "observations": "",     # espacio para notas a mano
        })

    return rows

def build_paid_passenger_rows(tickets_qs) -> List[Dict[str, Any]]:
    """
    Convierte el queryset de PAGANTES en filas planas (dicts) para JSON/PDF/XLSX/DOCX.
    Mantiene un formato parecido a los otros reportes.
    """
    rows: List[Dict[str, Any]] = []

    def _office_label(office):
        return (getattr(office, "name", None) or getattr(office, "code", "") or "")

    for t in tickets_qs:
        p = t.passenger

        rows.append({
            "departure_datetime": getattr(t.departure, "scheduled_departure_at", None),
            "bus": getattr(getattr(t.departure, "bus", None), "code", None),

            "deck": getattr(t.seat, "deck", None),
            "seat": getattr(t.seat, "number", t.seat_id),

            "origin": _office_label(t.origin),
            "destination": _office_label(t.destination),

            "pasajeros": f"{getattr(p, 'nombres', '')} {getattr(p, 'apellidos', '')}".strip() or str(p),
            "doc": f"{getattr(p, 'tipo_doc', '')} {getattr(p, 'nro_doc', '')}".strip(),

            # Extras útiles (opcionales, no rompen si no existen)
            "ticket_id": getattr(t, "id", None),
            "ticket_status": getattr(t, "status", None),
            "order_status": getattr(getattr(t, "order", None), "status", None),
            "price": str(getattr(t, "price", "")) if getattr(t, "price", None) is not None else "",
        })

    return rows
