from __future__ import annotations

from decimal import Decimal
from typing import Callable, Iterable, Optional, Sequence

from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from django.core.exceptions import ValidationError

from typing import Optional, Callable
import logging
logger = logging.getLogger(__name__)
DEC2 = Decimal("0.01")
from .models import (
    Order,
    Ticket,
    Payment,
    PaymentMethod,
    Receipt,
    Refund,
    Invoice,
    InvoiceLine,
)
from operaciones.models import Departure, Seat, Office
from pasajeros.models import Passenger
from .models import TicketAttendance
DEC2 = Decimal("0.01")


# ======================================================
# Helpers de validación de tramos (si los usas)
# ======================================================
def _route_segment_overlaps(
    *,
    departure: Departure,
    origin_id: int,
    destination_id: int,
    other_origin_id: int,
    other_destination_id: int,
) -> bool:
    """
    Devuelve True si [origin -> destination] solapa con [other_origin -> other_destination]
    según el orden de paradas en la ruta de departure.
    """
    stops = {rs.office_id: rs.order for rs in departure.route.stops.all()}
    a1, a2 = stops.get(origin_id), stops.get(destination_id)
    b1, b2 = stops.get(other_origin_id), stops.get(other_destination_id)
    if None in (a1, a2, b1, b2):
        # si falta info, se asume solape por seguridad
        return True
    # solapan si los intervalos se intersectan en 1D
    return not (a2 <= b1 or b2 <= a1)

# imports necesarios arriba del archivo
from django.utils import timezone
from django.db import transaction

# --- helper interno ---
def _mark_order_tickets_paid(order, *, paid_at=None) -> int:
    """
    Marca como PAID todos los tickets de la orden que sigan en RESERVED.
    Devuelve la cantidad actualizada.
    """
    ts = paid_at or timezone.now()
    qs = (order.tickets
                .select_for_update()                  # bloquea filas durante la tx
                .filter(status=Ticket.STATUS_RESERVED))
    updated = qs.update(status=Ticket.STATUS_PAID, paid_at=ts)
    return updated


# ======================================================
# 1) Crear una ORDER con N TICKETS de forma segura
#    - Lock pesimista sobre las filas de Seat involucradas
#    - Revalida disponibilidad (y, si aplica, solape por tramos)
# ======================================================
# ======================================================
# 1) Crear una ORDER con N TICKETS de forma segura
#    - Lock pesimista sobre las filas de Seat involucradas
#    - Revalida disponibilidad (y, si aplica, solape por tramos)
# ======================================================
@transaction.atomic
def create_order_with_tickets_safe(
    *,
    buyer_name: str,
    buyer_doc: str | None = None,
    departure_id: int,
    office_sold_id: int,
    seller_user,
    tickets: Sequence[dict],
) -> Order:
    """
    Crea una Order y sus Tickets. Bloquea los Seat indicados para evitar doble venta concurrente.
    Espera tickets como dicts con: passenger_id, seat_id, price, (opcional) guardian_id,
    guardian_relation, defensoria_form_number.
    """
    dep: Departure = (
        Departure.objects.select_related("route", "route__origin", "route__destination")
        .get(pk=departure_id)
    )

    # extremos del tramo por defecto (ruta completa de la salida)
    route = dep.route
    origin_id = route.origin.id if route and route.origin_id else None
    destination_id = route.destination.id if route and route.destination_id else None

    if origin_id is None or destination_id is None:
        raise ValidationError("La salida no tiene origen/destino configurados en la ruta.")

    # --- Lock de asientos involucrados
    seat_ids = sorted({int(t["seat_id"]) for t in tickets})
    locked_seats = list(
        Seat.objects.select_for_update().filter(pk__in=seat_ids).order_by("id")
    )
    if len(locked_seats) != len(seat_ids):
        raise ValidationError("Uno o más asientos no existen.")

    # Verificar pertenencia de los asientos al bus de la salida
    for s in locked_seats:
        if s.bus_id != dep.bus_id:
            raise ValidationError(f"El asiento {s.id} no pertenece al bus de la salida.")

    # --- Conflictos por ocupación/solape
    existing = (
        Ticket.objects.select_related("order")
        .filter(departure_id=departure_id, seat_id__in=seat_ids)
        .exclude(status=Ticket.STATUS_CANCELLED)
    )
    existing_by_seat: dict[int, list[Ticket]] = {}
    for t in existing:
        existing_by_seat.setdefault(t.seat_id, []).append(t)

    for spec in tickets:
        seat_id = int(spec["seat_id"])
        for prev in existing_by_seat.get(seat_id, []):
            if _route_segment_overlaps(
                departure=dep,
                origin_id=origin_id,
                destination_id=destination_id,
                other_origin_id=prev.origin_id,
                other_destination_id=prev.destination_id,
            ):
                raise ValidationError(f"Asiento {seat_id} ya ocupado en un tramo solapado.")

    # --- Crear ORDER (con buyer_* y extremos de tramo)
    order = Order.objects.create(
        buyer_name=buyer_name,
        buyer_doc=(buyer_doc or "").strip() or None,
        departure=dep,
        origin_id=origin_id,
        destination_id=destination_id,
        office_sold_id=office_sold_id,
        seller=seller_user,
        status=Order.STATUS_OPEN,
    )

    # --- Crear TICKETS (cada uno con su passenger_id)
    to_create: list[Ticket] = []
    for spec in tickets:
        passenger_id = int(spec["passenger_id"])
        seat_id = int(spec["seat_id"])
        price = Decimal(spec["price"])
        guardian_id = int(spec["guardian_id"]) if spec.get("guardian_id") else None

        to_create.append(
            Ticket(
                order=order,
                passenger_id=passenger_id,
                guardian_id=guardian_id,
                guardian_relation=(spec.get("guardian_relation") or "").strip() or "",
                defensoria_form_number=(spec.get("defensoria_form_number") or "").strip() or "",
                departure_id=departure_id,
                seat_id=seat_id,
                origin_id=origin_id,
                destination_id=destination_id,
                office_sold_id=office_sold_id,
                seller=seller_user,
                status=Ticket.STATUS_RESERVED,
                price=price.quantize(DEC2),
            )
        )

    # 👇 Primero inserta tickets
    Ticket.objects.bulk_create(to_create)

    # 👇 Ahora sí, crea Attendance para los tickets ya persistidos
    tickets_qs = order.tickets.all().only("id")  # evita traer columnas innecesarias
    atts = [TicketAttendance(ticket=t) for t in tickets_qs]
    TicketAttendance.objects.bulk_create(atts, ignore_conflicts=True)

    # Recalcular totales
    order.recompute_totals()
    return order


# ======================================================
# Asistencia / Embarque / Cierre
# ======================================================
@transaction.atomic
def mark_ticket_present_safe(*, ticket_id: str, office_id: int | None, by_user):
    t = Ticket.objects.select_for_update().get(pk=ticket_id)
    if t.status == Ticket.STATUS_CANCELLED:
        raise ValidationError("No se puede marcar presente: ticket anulado.")
    att, _ = TicketAttendance.objects.select_for_update().get_or_create(ticket=t)
    office = Office.objects.get(pk=office_id) if office_id else None

    if not att.presented_at:
        att.presented_at = timezone.now()
    if office:
        att.office = office
    att.recorded_by = by_user
    if att.outcome != TicketAttendance.OUTCOME_BOARDED:
        att.outcome = TicketAttendance.OUTCOME_PRESENT
    att.save(update_fields=["presented_at","office","recorded_by","outcome","updated_at"])
    return att


@transaction.atomic
def mark_ticket_boarded_safe(*, ticket_id: str, by_user):
    t = Ticket.objects.select_for_update().get(pk=ticket_id)
    if t.status == Ticket.STATUS_CANCELLED:
        raise ValidationError("No se puede embarcar: ticket anulado.")
    att, _ = TicketAttendance.objects.select_for_update().get_or_create(ticket=t)
    if not att.presented_at:
        att.presented_at = timezone.now()
    att.boarded_at = timezone.now()
    att.recorded_by = by_user
    att.outcome = TicketAttendance.OUTCOME_BOARDED
    att.save(update_fields=["presented_at","boarded_at","recorded_by","outcome","updated_at"])
    return att


@transaction.atomic
def close_boarding_for_departure_safe(*, departure_id: str, by_user=None) -> int:
    dep = Departure.objects.select_for_update().get(pk=departure_id)
    t_qs = (
        Ticket.objects
        .select_for_update()
        .filter(departure=dep)
        .exclude(status=Ticket.STATUS_CANCELLED)
    )

    updated = 0
    for t in t_qs:
        att, _ = TicketAttendance.objects.select_for_update().get_or_create(ticket=t)
        if att.boarded_at is None and att.outcome != TicketAttendance.OUTCOME_NO_SHOW:
            att.outcome = TicketAttendance.OUTCOME_NO_SHOW
            if by_user:
                att.recorded_by = by_user
            att.save(update_fields=["outcome","recorded_by","updated_at"])
            updated += 1
    return updated


# ======================================================
# Report data (para views)
# ======================================================
def list_present_attendances(date, bus_code: str | None = None):
    qs = (
        TicketAttendance.objects
        .select_related("ticket__passenger","ticket__seat","ticket__departure__bus",
                        "ticket__origin","ticket__destination")
        .filter(ticket__departure__scheduled_departure_at__date=date,
                outcome__in=[TicketAttendance.OUTCOME_PRESENT, TicketAttendance.OUTCOME_BOARDED])
    )
    if bus_code:
        qs = qs.filter(ticket__departure__bus__code=bus_code)
    return qs


def list_no_show_attendances(date, bus_code: str | None = None):
    qs = (
        TicketAttendance.objects
        .select_related("ticket__passenger","ticket__seat","ticket__departure__bus",
                        "ticket__origin","ticket__destination")
        .filter(ticket__departure__scheduled_departure_at__date=date,
                outcome=TicketAttendance.OUTCOME_NO_SHOW)
    )
    if bus_code:
        qs = qs.filter(ticket__departure__bus__code=bus_code)
    return qs


# ======================================================
# 2) Registrar un PAGO contra una ORDER (idempotente por transaction_id)
#    - Lock de la ORDER
#    - Valida sobrepago al confirmar
# ======================================================


@transaction.atomic
def record_payment_safe(
    *,
    order_id: str,
    method_code: str | None = None,
    method_id: int | None = None,
    amount: Decimal | str | float,
    currency: str = "BOB",
    # Soporta ambos nombres; 'cashier' es alias de 'cashier_user'
    cashier=None,
    cashier_user=None,
    office_id: Optional[int] = None,
    transaction_id: Optional[str] = None,  # idempotencia
    confirm: bool = False,
    receipt_email: Optional[str] = None,    # 👈 NUEVO: email para recibo
) -> Payment:
    """
    Crea un Payment sobre la Order. Si `transaction_id` ya existe, retorna ese Payment.
    Si confirm=True, valida que no exceda el saldo.
    Acepta 'cashier' o 'cashier_user' (alias).
    Guarda `receipt_email` en el modelo si está disponible.
    """

    # Normalizar cajero (alias)
    if cashier is not None and cashier_user is not None and cashier != cashier_user:
        raise ValidationError("Parámetros 'cashier' y 'cashier_user' no coinciden.")
    cashier_final = cashier if cashier is not None else cashier_user

    # Idempotencia por transaction_id (si se provee)
    if transaction_id:
        existing = Payment.objects.filter(transaction_id=transaction_id).first()
        if existing:
            return existing

    # Bloquear la orden para escritura durante el registro del pago
    order: Order = Order.objects.select_for_update().get(pk=order_id)

    # Resolver método de pago
    if method_id is None and method_code is None:
        raise ValidationError("Debe especificar method_id o method_code.")
    if method_id is not None:
        method = PaymentMethod.objects.get(pk=method_id)
    else:
        method = PaymentMethod.objects.get(code=method_code)

    # Convertir monto a Decimal de forma segura
    amount_dec = Decimal(str(amount)).quantize(DEC2)

    status = Payment.STATUS_CONFIRMED if confirm else Payment.STATUS_PENDING

    # Pre-validación de sobrepago si ya se quiere confirmar
    if status == Payment.STATUS_CONFIRMED and order.total_amount > 0:
        # Refrescar totales en memoria
        order.recompute_totals(persist=False)
        due = (order.total_amount - order.paid_amount).quantize(DEC2)
        if amount_dec > due:
            raise ValidationError("El pago excede el saldo pendiente de la orden.")

    # Email a guardar: el pasado explícitamente o el que tenga la orden
    receipt_email_final = (
        receipt_email
        or getattr(getattr(order, "buyer", None), "email", None)
        or getattr(order, "buyer_email", None)
        or getattr(order, "contact_email", None)
    )

    pay = Payment(
        order=order,
        method=method,
        amount=amount_dec,
        currency=currency,
        transaction_id=transaction_id or "",
        status=status,
        office_id=office_id,
        cashier=cashier_final,
        paid_at=timezone.now() if status == Payment.STATUS_CONFIRMED else None,
        email=receipt_email_final,
    )
    pay.full_clean()
    pay.save()

    # Recalcular y persistir totales/estado de la orden
    order.recompute_totals()  # <- Esto actualiza order.paid_amount/total_amount

    # 🔽 NUEVO: si el pago fue confirmado y la orden quedó saldada,
    #           marcamos los tickets como PAID con paid_at = pay.paid_at
    if pay.status == Payment.STATUS_CONFIRMED:
        # Refresca montos (por si la lógica los recalcula en memoria)
        order.refresh_from_db(fields=["total_amount", "paid_amount"])

        if (order.total_amount or 0) <= (order.paid_amount or 0):
            updated = _mark_order_tickets_paid(order, paid_at=pay.paid_at)
            # (opcional) log de auditoría:
            # audit_log(user=cashier_final, action="tickets_mark_paid",
            #           entity="Order", record_id=str(order.id),
            #           extra={"updated_tickets": updated})
    return pay

# ======================================================
# 3) Confirmar un pago existente de forma segura
#    - Lock Payment + Order
# ======================================================
@transaction.atomic
def confirm_payment_safe(*, payment_id: str) -> Payment:
    payment: Payment = Payment.objects.select_for_update().get(pk=payment_id)
    order: Order = Order.objects.select_for_update().get(pk=payment.order_id)

    if payment.status == Payment.STATUS_CONFIRMED:
        return payment  # idempotente

    # Validación contra saldo actual
    order.recompute_totals(persist=False)
    due = (order.total_amount - order.paid_amount).quantize(DEC2)
    if order.total_amount > 0 and payment.amount > due:
        raise ValidationError("El pago excede el saldo pendiente de la orden.")

    payment.status = Payment.STATUS_CONFIRMED
    if not payment.paid_at:
        payment.paid_at = timezone.now()
    payment.full_clean()
    payment.save()

    order.recompute_totals()
    return payment


# ======================================================
# 4) Crear devolución (refund) de forma segura
#    - Lock Payment
#    - Valida saldo reembolsable
# ======================================================
@transaction.atomic
def create_refund_safe(
    *,
    payment_id: str,
    amount: Decimal,
    reason: str = "",
    processed_by=None,
    confirm_immediately: bool = True,
) -> Refund:
    payment: Payment = Payment.objects.select_for_update().get(pk=payment_id)

    if payment.status not in [Payment.STATUS_CONFIRMED, Payment.STATUS_PARTIALLY_REFUNDED]:
        raise ValidationError("Solo se puede devolver pagos confirmados.")

    if amount is None or amount <= 0:
        raise ValidationError("El monto de la devolución debe ser mayor a 0.")

    if amount > payment.refundable_remaining:
        raise ValidationError("El monto excede el saldo reembolsable del pago.")

    refund = Refund(
        payment=payment,
        amount=Decimal(amount),
        currency=payment.currency,
        reason=reason,
        processed_by=processed_by,
        status=Refund.STATUS_CONFIRMED if confirm_immediately else Refund.STATUS_PENDING,
        processed_at=timezone.now() if confirm_immediately else None,
    )
    refund.full_clean()
    refund.save()
    # El save() de Refund ya ajusta Payment y recomputa Order
    return refund

def _generate_receipt_number(*, office: Office | None) -> str:
    """Prefijo por oficina + fecha YYYYMMDD + timestamp."""
    pref = f"{getattr(office, 'code', '')}-" if office and getattr(office, "code", None) else "SR-"
    ts = timezone.localtime().strftime("%Y%m%d")
    return f"{pref}{ts}-{int(timezone.now().timestamp())}"


@transaction.atomic
def issue_receipt_safe(
    *,
    payment_id: str,
    number: Optional[str],                         # ← puede venir vacío; lo generamos
    issuer_office_id: int,
    issuer,
    total_amount: Optional[Decimal | str | float] = None,
    currency: str = "BOB",
    notes: str = "",
    build_pdf_callback: Optional[Callable[[Receipt], None]] = None
, on_ready: Callable[[Receipt], None] | None = None) -> Receipt:
    """
    Emite un Receipt 1:1 para el Payment indicado (idempotente).
    Genera el PDF EN POST-COMMIT (on_commit) usando 'build_pdf_callback' si se provee;
    si no, usa utils.pdf_receipts.generate_receipt_pdf.
    """
    # 1) Lock del pago dentro de la transacción
    payment: Payment = Payment.objects.select_for_update().get(pk=payment_id)

    # 2) Idempotencia
    if hasattr(payment, "receipt"):
        return payment.receipt

    # 3) Validar estado
    estados_ok = {
        Payment.STATUS_CONFIRMED,
        getattr(Payment, "STATUS_PARTIALLY_REFUNDED", "PARTIALLY_REFUNDED"),
        getattr(Payment, "STATUS_REFUNDED", "REFUNDED"),
    }
    if payment.status not in estados_ok:
        raise ValidationError("Solo se puede emitir recibo para pagos confirmados o similares.")

    # 4) Monto y moneda
    amount = (Decimal(str(total_amount)).quantize(DEC2) if total_amount is not None else payment.amount)

    # 5) Número (si no vino)
    if not number:
        office = payment.office or payment.order.office_sold
        number = _generate_receipt_number(office=office)

    # 6) Crear el recibo
    receipt = Receipt(
        payment=payment,
        number=number,
        issued_at=timezone.now(),
        total_amount=amount,
        currency=currency or payment.currency,
        issuer_office_id=issuer_office_id,
        issuer=issuer,
        notes=notes or "",
        status=Receipt.STATUS_ISSUED,
    )
    receipt.full_clean()
    receipt.save()

    def _post_commit():
        try:
            # 1) Generar y guardar URL del PDF
            from .utils.pdf_receipts import generate_receipt_pdf
            generate_receipt_pdf(receipt)

            # 2) Refrescar para leer receipt_pdf
            receipt.refresh_from_db(fields=["receipt_pdf"])

            # 3) Disparar callback del llamador (ej. enviar email con la URL)
            if on_ready:
                on_ready(receipt)

        except Exception:
            logger.exception("Fallo generando PDF de recibo %s", receipt.number)

    transaction.on_commit(_post_commit)
    return receipt
# ======================================================
# 6) Emitir factura única por Order
#    - Lock Order
# ======================================================
@transaction.atomic
def issue_invoice_for_order_safe(
    *,
    order_id: str,
    number: str,
    currency: str = "BOB",
    build_pdf_callback: Optional[Callable[[Invoice], None]] = None,
) -> Invoice:
    order: Order = Order.objects.select_for_update().get(pk=order_id)
    order.recompute_totals(persist=False)

    if order.status != Order.STATUS_PAID:
        raise ValidationError("Solo se puede facturar una orden completamente pagada.")

    if hasattr(order, "invoice"):
        return order.invoice  # idempotente

    inv = Invoice.objects.create(
        order=order,
        number=number,
        status=Invoice.STATUS_ISSUED,
        total_amount=order.total_amount,
        currency=currency,
    )

    # Crear líneas (1 por ticket)
    lines = []
    for t in order.tickets.all():
        desc = f"Ticket {t.id} - {t.origin.code}->{t.destination.code} - Seat {t.seat_id}"
        lines.append(
            InvoiceLine(
                invoice=inv,
                ticket=t,
                description=desc,
                qty=Decimal("1.00"),
                unit_price=t.price,
                total=t.price,
            )
        )
    InvoiceLine.objects.bulk_create(lines)

    if build_pdf_callback:
        def _post_commit():
            try:
                build_pdf_callback(inv)
            except Exception:
                pass
        transaction.on_commit(_post_commit)

    return inv


# ======================================================
# 7) Cancelar TICKET de forma segura
#    - Lock Ticket
#    - Solo si no hay pagos netos sobre su ORDER o si tu política lo permite
# ======================================================
@transaction.atomic
def cancel_ticket_safe(*, ticket_id: str) -> Ticket:
    ticket: Ticket = Ticket.objects.select_for_update().get(pk=ticket_id)
    if ticket.status == Ticket.STATUS_CANCELLED:
        return ticket

    # Política simple: no permitir cancelar si la ORDER está pagada o hay neto pagado > 0
    order: Order = Order.objects.select_for_update().get(pk=ticket.order_id)
    order.recompute_totals(persist=False)
    if order.paid_amount > 0:
        raise ValidationError("No se puede anular el ticket: la orden tiene pagos confirmados.")

    ticket.status = Ticket.STATUS_CANCELLED
    ticket.full_clean()
    ticket.save(update_fields=["status"])

    # Recalcula orden (baja total)
    order.recompute_totals()
    return ticket


# ======================================================
# 8) Cancelar ORDER completa (anula todos los tickets)
#    - Lock Order + Tickets
#    - Solo si no hay pagos netos > 0 (o reembolsa primero)
# ======================================================
@transaction.atomic
def cancel_order_safe(*, order_id: str) -> Order:
    order: Order = Order.objects.select_for_update().get(pk=order_id)
    order.recompute_totals(persist=False)
    if order.paid_amount > 0:
        raise ValidationError("No se puede anular la orden: tiene pagos confirmados. Reembolsa primero.")

    # Anular todos los tickets
    qs = Ticket.objects.select_for_update().filter(order=order).exclude(status=Ticket.STATUS_CANCELLED)
    for t in qs:
        t.status = Ticket.STATUS_CANCELLED
        t.save(update_fields=["status"])

    order.status = Order.STATUS_CANCELLED
    order.save(update_fields=["status"])
    return order


# ======================================================
# 9) Marcar No-Show de un ticket
#    - Lock Ticket (y opcionalmente Order si tu política impacta totales)
# ======================================================
@transaction.atomic
def mark_no_show_safe(*, ticket_id: str) -> TicketAttendance:
    t = Ticket.objects.select_for_update().get(pk=ticket_id)
    if t.status == Ticket.STATUS_CANCELLED:
        raise ValidationError("No se puede marcar no-show en un ticket anulado.")
    att, _ = TicketAttendance.objects.select_for_update().get_or_create(ticket=t)
    att.outcome = TicketAttendance.OUTCOME_NO_SHOW
    att.save(update_fields=["outcome","updated_at"])
    return att


# ======================================================
# 10) Utilidades de ocupación para un Departure
# ======================================================
def list_occupied_seat_ids(departure_id: int) -> list[int]:
    """
    Retorna IDs de Seat ocupados (no CANCELLED) para una salida.
    Si manejas tramos, esto es “ocupado en algún tramo”.
    """
    return list(
        Ticket.objects.filter(departure_id=departure_id)
        .exclude(status=Ticket.STATUS_CANCELLED)
        .values_list("seat_id", flat=True)
        .distinct()
    )


def is_seat_free_for_segment(
    *,
    departure_id: int,
    seat_id: int,
    origin_id: int,
    destination_id: int,
) -> bool:
    """
    True si seat está libre para el tramo indicado (considerando solapes).
    """
    dep = Departure.objects.select_related("route").get(pk=departure_id)
    existing = Ticket.objects.filter(
        departure_id=departure_id,
        seat_id=seat_id,
    ).exclude(status=Ticket.STATUS_CANCELLED)

    for t in existing:
        if _route_segment_overlaps(
            departure=dep,
            origin_id=origin_id,
            destination_id=destination_id,
            other_origin_id=t.origin_id,
            other_destination_id=t.destination_id,
        ):
            return False
    return True

# apps/ventas/services.py (añade esto)

from typing import Sequence, Optional, Dict, Any
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError

from .models import Ticket, TicketAttendance
from operaciones.models import Office


def list_tickets_for_departure(departure_id: str):
    """
    Lista TODOS los tickets de una salida (excluye CANCELLED),
    con datos listos para UI / reportes (pasajeros, seat, origin/destination y attendance).
    """
    return (
        Ticket.objects
        .select_related(
            "pasajeros", "seat", "origin", "destination",
            "departure__bus", "departure__route", "attendance"
        )
        .filter(departure_id=departure_id)
        .exclude(status=Ticket.STATUS_CANCELLED)
        .order_by("seat__deck", "seat__number", "created_at")
    )


@transaction.atomic
def apply_attendance_bulk(
    *,
    departure_id: str,
    updates: Sequence[Dict[str, Any]],
    by_user,
    office_id: Optional[int] = None,
) -> Dict[str, int]:
    """
    Marca asistencias en BLOQUE para una salida.

    Parámetros
    ----------
    departure_id: str
        ID de la salida.
    updates: list[dict]
        Cada dict debe tener:
          - ticket_id (str)
          - outcome (str): "PRESENT" | "BOARDED" | "NO_SHOW"
          - notes (str, opcional)
          - presented_at / boarded_at (datetime opcionales) si quieres forzar timestamps

        Ejemplo:
        updates = [
          {"ticket_id": "uuid-1", "outcome": "PRESENT"},
          {"ticket_id": "uuid-2", "outcome": "BOARDED", "notes": "Puerta 3"},
          {"ticket_id": "uuid-3", "outcome": "NO_SHOW"},
        ]

    by_user: User
        Usuario que registra.
    office_id: int | None
        Oficina desde la que se registra (opcional).

    Reglas
    ------
    - Valida que todos los tickets pertenezcan a la salida y que no estén CANCELLED.
    - Crea el TicketAttendance si no existe.
    - "PRESENT" fija presented_at (si no existe) y outcome=PRESENT (salvo si ya estaba BOARDED).
    - "BOARDED" asegura presented_at (si no había), fija boarded_at y outcome=BOARDED.
    - "NO_SHOW" fija outcome=NO_SHOW.
    - Concatena notes si ya había notas previas.
    - Devuelve contadores de acciones aplicadas.

    Retorna
    -------
    dict: {"present": X, "boarded": Y, "no_show": Z, "skipped": K}
    """
    allowed = {
        TicketAttendance.OUTCOME_PRESENT,
        TicketAttendance.OUTCOME_BOARDED,
        TicketAttendance.OUTCOME_NO_SHOW,
    }
    if not updates:
        return {"present": 0, "boarded": 0, "no_show": 0, "skipped": 0}

    # Traer tickets de la salida y validar
    ids = [u.get("ticket_id") for u in updates if u.get("ticket_id")]
    if not ids:
        raise ValidationError("El payload 'updates' no contiene ticket_id válidos.")

    tickets = {
        str(t.id): t
        for t in (
            Ticket.objects
            .select_for_update()
            .filter(departure_id=departure_id, id__in=ids)
            .exclude(status=Ticket.STATUS_CANCELLED)
        )
    }
    # revisa que no falte ninguno y que todos pertenezcan a la salida
    missing = [tid for tid in ids if tid not in tickets]
    if missing:
        raise ValidationError(f"Tickets inválidos para la salida o cancelados: {missing}")

    office = Office.objects.get(pk=office_id) if office_id else None

    counters = {"present": 0, "boarded": 0, "no_show": 0, "skipped": 0}

    for item in updates:
        tid = str(item["ticket_id"])
        outcome = str(item.get("outcome", "")).upper().strip()
        if outcome not in allowed:
            counters["skipped"] += 1
            continue

        t = tickets[tid]
        att, _ = TicketAttendance.objects.select_for_update().get_or_create(ticket=t)

        notes = (item.get("notes") or "").strip()
        now = timezone.now()

        if office:
            att.office = office
        att.recorded_by = by_user

        if outcome == TicketAttendance.OUTCOME_PRESENT:
            if not att.presented_at:
                att.presented_at = item.get("presented_at") or now
            # si ya estaba BOARDED, no lo bajes
            if att.outcome != TicketAttendance.OUTCOME_BOARDED:
                att.outcome = TicketAttendance.OUTCOME_PRESENT
            counters["present"] += 1

        elif outcome == TicketAttendance.OUTCOME_BOARDED:
            # asegurar presented_at
            if not att.presented_at:
                att.presented_at = item.get("presented_at") or now
            att.boarded_at = item.get("boarded_at") or now
            att.outcome = TicketAttendance.OUTCOME_BOARDED
            counters["boarded"] += 1

        elif outcome == TicketAttendance.OUTCOME_NO_SHOW:
            # no-show no toca timestamps (solo outcome)
            att.outcome = TicketAttendance.OUTCOME_NO_SHOW
            counters["no_show"] += 1

        if notes:
            att.notes = (att.notes + " | " if att.notes else "") + notes

        att.save(update_fields=[
            "office", "recorded_by",
            "presented_at", "boarded_at",
            "outcome", "notes", "updated_at"
        ])

    return counters
