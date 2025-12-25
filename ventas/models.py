# apps/ventas/models.py
import uuid
from decimal import Decimal
from django.db import models
from django.conf import settings
from django.utils import timezone
from cloudinary.models import CloudinaryField
from decimal import Decimal
from django.db.models import Sum, Q

DEC2 = Decimal("0.01")
from operaciones.models import Departure, Seat, Office
from pasajeros.models import Passenger

DEC2 = Decimal("0.01")


# ======================================================
# PaymentMethod (Catálogo de métodos de pago)
# ======================================================
class PaymentMethod(models.Model):
    code = models.CharField(max_length=20, unique=True, db_index=True)  # p.ej. CASH, CARD, QR
    name = models.CharField(max_length=60)
    active = models.BooleanField(default=True)
    notes = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["code"]
        indexes = [
            models.Index(fields=["code"]),
            models.Index(fields=["active"]),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


# ======================================================
# Order (Venta)
# ======================================================
class Order(models.Model):
    STATUS_OPEN = "OPEN"
    STATUS_PAID = "PAID"
    STATUS_CANCELLED = "CANCELLED"

    STATUS_CHOICES = [
        (STATUS_OPEN, "Abierta"),
        (STATUS_PAID, "Pagada"),
        (STATUS_CANCELLED, "Cancelada"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Titular de la compra (no necesariamente pasajero)
    buyer_name = models.CharField(max_length=120, blank=True, null=True)
    buyer_doc = models.CharField(max_length=40, blank=True, null=True)

    departure = models.ForeignKey(Departure, on_delete=models.PROTECT, related_name="orders")

    origin = models.ForeignKey(
        Office, on_delete=models.PROTECT, related_name="orders_origin",
        null=True, blank=True
    )
    destination = models.ForeignKey(
        Office, on_delete=models.PROTECT, related_name="orders_destination",
        null=True, blank=True
    )

    office_sold = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="orders")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders_sold_by")

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_OPEN)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["departure", "origin", "destination"]),
        ]

    def __str__(self):
        tramo = f"{self.origin.code}->{self.destination.code}" if self.origin_id and self.destination_id else "—"
        return f"ORDER {self.id} • {self.buyer_name or 'N/A'} • {tramo}"

    # dentro de Order
    def recompute_totals(self, *, persist: bool = True) -> None:
        """
        Recalcula total_amount (suma de tickets no cancelados) y paid_amount
        (pagos confirmados menos reembolsos confirmados). Actualiza status.
        Si persist=True guarda los cambios.
        """
        from .models import Ticket, Payment, Refund  # evitar ciclos

        # Total por tickets (excluye cancelados)
        total = (
                self.tickets.exclude(status=Ticket.STATUS_CANCELLED)
                .aggregate(s=Sum("price"))["s"]
                or Decimal("0.00")
        ).quantize(DEC2)

        # Pagos confirmados (puedes ajustar los estados según tu enum)
        pagos_confirmados = (
                Payment.objects.filter(
                    order=self,
                    status__in=[
                        Payment.STATUS_CONFIRMED,
                        getattr(Payment, "STATUS_PARTIALLY_REFUNDED", None),
                        getattr(Payment, "STATUS_REFUNDED", None),
                    ],
                )
                .aggregate(s=Sum("amount"))["s"]
                or Decimal("0.00")
        ).quantize(DEC2)

        # Reembolsos confirmados
        reembolsos = (
                Refund.objects.filter(
                    payment__order=self,
                    status=getattr(Refund, "STATUS_CONFIRMED", "CONFIRMED"),
                )
                .aggregate(s=Sum("amount"))["s"]
                or Decimal("0.00")
        ).quantize(DEC2)

        paid = (pagos_confirmados - reembolsos).quantize(DEC2)

        # Asigna campos
        self.total_amount = total
        self.paid_amount = paid

        # Actualiza status solo si no está cancelada
        if self.status != self.STATUS_CANCELLED:
            if total > 0 and paid >= total:
                self.status = self.STATUS_PAID
            else:
                self.status = self.STATUS_OPEN

        if persist:
            self.save(update_fields=["total_amount", "paid_amount", "status"])


# ======================================================
# Ticket (1 asiento para 1 pasajero)
# ======================================================
class Ticket(models.Model):
    STATUS_RESERVED = "RESERVED"
    STATUS_PAID = "PAID"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_NO_SHOW = "NO_SHOW"

    STATUS_CHOICES = [
        (STATUS_RESERVED, "Reservado"),
        (STATUS_PAID, "Pagado"),
        (STATUS_CANCELLED, "Anulado"),
        (STATUS_NO_SHOW, "No se presentó"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="tickets")

    passenger = models.ForeignKey(Passenger, on_delete=models.PROTECT, related_name="tickets")
    departure = models.ForeignKey(Departure, on_delete=models.PROTECT, related_name="tickets")
    seat = models.ForeignKey(Seat, on_delete=models.PROTECT, related_name="tickets")

    origin = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="tickets_origin")
    destination = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="tickets_destination")

    office_sold = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="tickets_sold")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tickets_sold_by")

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_RESERVED)
    price = models.DecimalField(max_digits=10, decimal_places=2)

    # Menores
    guardian = models.ForeignKey(
        Passenger, on_delete=models.PROTECT, related_name="tickets_as_guardian",
        null=True, blank=True
    )
    guardian_relation = models.CharField(max_length=40, blank=True, null=True)
    defensoria_form_number = models.CharField(max_length=40, blank=True, null=True)

    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["departure", "seat"]),
            models.Index(fields=["status"]),
            models.Index(fields=["departure", "origin", "destination"]),
        ]
        unique_together = ("departure", "seat", "origin", "destination")

    def __str__(self):
        tramo = f"{self.origin.code}->{self.destination.code}"
        return f"{self.passenger} • Seat {self.seat_id} • {tramo}"


# ======================================================
# Payment (Pago)
# ======================================================
class Payment(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_CONFIRMED = "CONFIRMED"
    STATUS_FAILED = "FAILED"
    STATUS_PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
    STATUS_REFUNDED = "REFUNDED"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pendiente"),
        (STATUS_CONFIRMED, "Confirmado"),
        (STATUS_FAILED, "Fallido"),
        (STATUS_PARTIALLY_REFUNDED, "Parcialmente devuelto"),
        (STATUS_REFUNDED, "Devuelto"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    order = models.ForeignKey("ventas.Order", on_delete=models.PROTECT, related_name="payments")
    method = models.ForeignKey(PaymentMethod, on_delete=models.PROTECT, related_name="payments")

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="BOB")

    transaction_id = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="payments", null=True, blank=True)
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payments_taken", null=True, blank=True)
    email = models.EmailField(blank=True, null=True, help_text="Correo del pagador (para enviar recibo)")
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["order", "status"]),
            models.Index(fields=["method"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["email"]),
        ]

    def __str__(self):
        return f"PAY {self.id} • {self.order_id} • {self.amount} {self.currency}"


# ======================================================
# Receipt (Recibo) - 1:1 con Payment
# ======================================================
class Receipt(models.Model):
    STATUS_ISSUED = "ISSUED"
    STATUS_VOID = "VOID"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="receipt")
    number = models.CharField(max_length=40, unique=True, db_index=True)
    issued_at = models.DateTimeField(default=timezone.now)

    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="BOB")

    issuer_office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="receipts")
    issuer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="receipts_issued")

    status = models.CharField(max_length=10, choices=[(STATUS_ISSUED, "Emitido"), (STATUS_VOID, "Anulado")], default=STATUS_ISSUED)
    notes = models.CharField(max_length=160, blank=True)

    receipt_pdf = CloudinaryField("receipt_pdf", folder="ventas/receipts", blank=True, null=True)

    class Meta:
        ordering = ["-issued_at"]
        indexes = [
            models.Index(fields=["number"]),
            models.Index(fields=["status"]),
            models.Index(fields=["issued_at"]),
        ]

    def __str__(self):
        return f"REC {self.number} • {self.total_amount} {self.currency}"


# ======================================================
# Refund (Devolución)
# ======================================================
class Refund(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_CONFIRMED = "CONFIRMED"
    STATUS_FAILED = "FAILED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="BOB")

    reason = models.CharField(max_length=160, blank=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="refunds_processed", null=True, blank=True)

    status = models.CharField(max_length=10, choices=[(STATUS_PENDING, "Pendiente"), (STATUS_CONFIRMED, "Confirmada"), (STATUS_FAILED, "Fallida")], default=STATUS_PENDING)
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    refund_pdf = CloudinaryField("refund_pdf", folder="ventas/refunds", blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["payment", "status"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"REF {self.id} • {self.amount} {self.currency}"


# ======================================================
# Invoice (Factura)
# ======================================================
class Invoice(models.Model):
    STATUS_DRAFT = "DRAFT"
    STATUS_ISSUED = "ISSUED"
    STATUS_VOID = "VOID"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="invoice")
    number = models.CharField(max_length=40, unique=True, db_index=True)

    issued_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=10, choices=[(STATUS_DRAFT, "Borrador"), (STATUS_ISSUED, "Emitida"), (STATUS_VOID, "Anulada")], default=STATUS_ISSUED)

    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="BOB")

    invoice_pdf = CloudinaryField("invoice_pdf", folder="ventas/invoices", blank=True, null=True)

    class Meta:
        ordering = ["-issued_at"]
        indexes = [
            models.Index(fields=["number"]),
            models.Index(fields=["status"]),
            models.Index(fields=["issued_at"]),
        ]

    def __str__(self):
        return f"INV {self.number} • {self.total_amount} {self.currency}"


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, null=True, blank=True)

    description = models.CharField(max_length=160)
    qty = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1.00"))
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        indexes = [models.Index(fields=["invoice"])]

# apps/ventas/models.py
from django.conf import settings
from django.db import models
from django.utils import timezone

class TicketAttendance(models.Model):
    OUTCOME_PENDING  = "PENDING"   # default
    OUTCOME_PRESENT  = "PRESENT"   # se apersonó (check-in)
    OUTCOME_BOARDED  = "BOARDED"   # subió al bus
    OUTCOME_NO_SHOW  = "NO_SHOW"   # no llegó a tiempo / no embarcó
    OUTCOME_CHOICES = [
        (OUTCOME_PENDING, "Pending"),
        (OUTCOME_PRESENT, "Present"),
        (OUTCOME_BOARDED, "Boarded"),
        (OUTCOME_NO_SHOW, "No show"),
    ]

    ticket = models.OneToOneField("ventas.Ticket", on_delete=models.CASCADE, related_name="attendance")
    # referencias operativas
    office = models.ForeignKey("operaciones.Office", on_delete=models.PROTECT, null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)

    # timestamps de proceso
    presented_at = models.DateTimeField(null=True, blank=True)  # hizo check-in en terminal
    boarded_at   = models.DateTimeField(null=True, blank=True)  # efectivamente subió
    outcome      = models.CharField(max_length=12, choices=OUTCOME_CHOICES, default=OUTCOME_PENDING)
    notes        = models.CharField(max_length=160, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["outcome"]),
            models.Index(fields=["office"]),
            models.Index(fields=["ticket"]),
        ]

    def mark_present(self, office=None, by=None, when=None, notes:str=""):
        self.presented_at = when or timezone.now()
        if office: self.office = office
        if by:     self.recorded_by = by
        self.outcome = self.OUTCOME_PRESENT
        if notes:  self.notes = (self.notes + " | " if self.notes else "") + notes
        self.save(update_fields=["presented_at","office","recorded_by","outcome","notes","updated_at"])

    def mark_boarded(self, by=None, when=None, notes:str=""):
        self.boarded_at = when or timezone.now()
        if by: self.recorded_by = by
        self.outcome = self.OUTCOME_BOARDED
        if notes:  self.notes = (self.notes + " | " if self.notes else "") + notes
        self.save(update_fields=["boarded_at","recorded_by","outcome","notes","updated_at"])

    def mark_no_show(self, by=None, when=None, notes:str=""):
        if by: self.recorded_by = by
        self.outcome = self.OUTCOME_NO_SHOW
        if notes:  self.notes = (self.notes + " | " if self.notes else "") + notes
        self.save(update_fields=["recorded_by","outcome","notes","updated_at"])
