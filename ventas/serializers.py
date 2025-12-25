from __future__ import annotations
from decimal import Decimal
from rest_framework import serializers

from .models import (
    Ticket, Payment, PaymentMethod, Refund, Receipt, Order, Invoice, InvoiceLine
)
from pasajeros.models import Passenger
from operaciones.models import Departure, Seat, Office
from . import services


# ----------------- helpers mini payloads -----------------
def _office_min(office: Office | None):
    if not office:
        return None
    return {"id": str(office.id), "code": office.code, "name": office.name}

def _user_min(u):
    if not u:
        return None
    return {
        "id": u.id,
        "username": u.get_username(),
        "full_name": getattr(u, "get_full_name", lambda: "")()
    }

# ===========================
# TICKETS
# ===========================
class TicketReadSerializer(serializers.ModelSerializer):
    passenger = serializers.SerializerMethodField()
    guardian = serializers.SerializerMethodField()
    departure = serializers.SerializerMethodField()
    seat = serializers.SerializerMethodField()
    origin = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()
    office_sold = serializers.SerializerMethodField()
    seller = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = [
            "id", "status", "price", "paid_at", "created_at",
            "pasajeros", "guardian", "departure", "seat",
            "origin", "destination", "office_sold", "seller",
            "guardian_relation", "defensoria_form_number",
        ]

    def get_passenger(self, obj: Ticket):
        p: Passenger = obj.passenger
        return {
            "id": str(p.id),
            "document": getattr(p, "nro_doc", None),
            "full_name": f"{p.nombres} {p.apellidos or ''}".strip(),
        }

    def get_guardian(self, obj: Ticket):
        g: Passenger = obj.guardian
        if not g:
            return None
        return {
            "id": str(g.id),
            "document": getattr(g, "nro_doc", None),
            "full_name": f"{g.nombres} {g.apellidos or ''}".strip(),
        }

    def get_departure(self, obj: Ticket):
        d: Departure = obj.departure
        return {
            "id": str(d.id),
            "scheduled_at": getattr(d, "scheduled_departure_at", None),
            "bus": getattr(d.bus, "plate", None) if getattr(d, "bus", None) else None,
            "route": getattr(d.route, "name", None) if getattr(d, "route", None) else None,
        }

    def get_seat(self, obj: Ticket):
        s: Seat = obj.seat
        return {"id": str(s.id), "number": s.number, "deck": getattr(s, "deck", None)}

    def get_origin(self, obj: Ticket): return _office_min(obj.origin)
    def get_destination(self, obj: Ticket): return _office_min(obj.destination)
    def get_office_sold(self, obj: Ticket): return _office_min(obj.office_sold)
    def get_seller(self, obj: Ticket): return _user_min(obj.seller)

class TicketInputSerializer(serializers.Serializer):
    passenger = serializers.PrimaryKeyRelatedField(queryset=Passenger.objects.all())
    seat = serializers.PrimaryKeyRelatedField(queryset=Seat.objects.all())
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    guardian = serializers.PrimaryKeyRelatedField(queryset=Passenger.objects.all(), required=False, allow_null=True)
    guardian_relation = serializers.CharField(max_length=40, required=False, allow_blank=True)
    defensoria_form_number = serializers.CharField(max_length=40, required=False, allow_blank=True)


# ===========================
# ORDERS
# ===========================
class _TicketInOrderSerializer(serializers.ModelSerializer):
    seat = serializers.SerializerMethodField()
    passenger = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ["id", "status", "price", "seat", "pasajeros"]

    def get_seat(self, obj: Ticket):
        s = obj.seat
        return {"id": str(s.id), "number": s.number, "deck": getattr(s, "deck", None)} if s else None

    def get_passenger(self, obj: Ticket):
        p = obj.passenger
        return {"id": str(p.id), "full_name": f"{p.nombres} {p.apellidos or ''}".strip()}


class OrderReadSerializer(serializers.ModelSerializer):
    departure = serializers.SerializerMethodField()
    origin = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()
    office_sold = serializers.SerializerMethodField()
    seller = serializers.SerializerMethodField()
    tickets = _TicketInOrderSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "id", "status",
            "buyer_name", "buyer_doc",
            "total_amount", "paid_amount",
            "departure", "origin", "destination",
            "office_sold", "seller",
            "created_at",
            "tickets",
        ]

    def get_departure(self, obj: Order):
        d = obj.departure
        return {"id": str(d.id), "scheduled_at": getattr(d, "scheduled_departure_at", None)} if d else None

    def get_origin(self, obj: Order): return _office_min(obj.origin)
    def get_destination(self, obj: Order): return _office_min(obj.destination)
    def get_office_sold(self, obj: Order): return _office_min(obj.office_sold)
    def get_seller(self, obj: Order): return _user_min(obj.seller)





class OrderCreateSerializer(serializers.Serializer):
    buyer_name = serializers.CharField(max_length=120)
    buyer_doc = serializers.CharField(max_length=40, required=False, allow_blank=True)
    departure = serializers.PrimaryKeyRelatedField(queryset=Departure.objects.all())
    office_sold = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all())
    tickets = TicketInputSerializer(many=True)

    def create(self, validated_data):
        request = self.context.get("request")
        seller = getattr(request, "user", None) if request else None

        tickets_data = validated_data.pop("tickets")
        return services.create_order_with_tickets_safe(
            buyer_name=validated_data["buyer_name"],
            buyer_doc=validated_data.get("buyer_doc"),
            departure_id=validated_data["departure"].id,
            office_sold_id=validated_data["office_sold"].id,
            seller_user=seller,
            tickets=[
                {
                    "passenger_id": t["pasajeros"].id,
                    "seat_id": t["seat"].id,
                    "price": t["price"],
                    "guardian_id": t.get("guardian").id if t.get("guardian") else None,
                    "guardian_relation": t.get("guardian_relation"),
                    "defensoria_form_number": t.get("defensoria_form_number"),
                }
                for t in tickets_data
            ]
        )


# ===========================
# PAYMENT METHODS
# ===========================
class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = ["id", "code", "name", "active", "notes"]

# ===========================
# PAYMENTS
# ===========================
class PaymentReadSerializer(serializers.ModelSerializer):
    order = serializers.PrimaryKeyRelatedField(read_only=True)
    method = PaymentMethodSerializer(read_only=True)
    office = serializers.SerializerMethodField()
    cashier = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id", "order", "method", "amount", "currency",
            "transaction_id", "status", "office", "cashier",
            "email",                # 👈 NUEVO
            "paid_at", "created_at",
        ]

    def get_office(self, obj: Payment): return _office_min(obj.office)
    def get_cashier(self, obj: Payment): return _user_min(obj.cashier)


class PaymentCreateSerializer(serializers.Serializer):
    order = serializers.PrimaryKeyRelatedField(queryset=Order.objects.all())
    method = serializers.PrimaryKeyRelatedField(queryset=PaymentMethod.objects.all())
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    currency = serializers.CharField(max_length=8, default="BOB")
    office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), required=False, allow_null=True)
    transaction_id = serializers.CharField(max_length=80, required=False, allow_blank=True)
    confirm = serializers.BooleanField(default=False)
    email = serializers.EmailField(required=False, allow_blank=True)  # 👈 NUEVO

    def create(self, validated_data):
        request = self.context.get("request")
        cashier = getattr(request, "user", None) if request else None

        return services.record_payment_safe(
            order_id=validated_data["order"].id,
            method_id=validated_data["method"].id,
            amount=validated_data["amount"],
            currency=validated_data.get("currency", "BOB"),
            cashier_user=cashier,  # 👈 importante: nombre del kwarg en tu service
            office_id=validated_data.get("office").id if validated_data.get("office") else None,
            transaction_id=(validated_data.get("transaction_id") or None),
            confirm=validated_data.get("confirm", False),
            receipt_email=(validated_data.get("email") or None),  # 👈 guarda en Payment y usará para recibo
        )


class PaymentConfirmSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
    email = serializers.EmailField(required=False, allow_blank=True)  # 👈 opcional para completar al confirmar

    def create(self, validated_data):
        return services.confirm_payment_safe(
            payment_id=str(validated_data["payment_id"]),
            receipt_email=(validated_data.get("email") or None),
        )

# ===========================
# REFUNDS
# ===========================
class RefundReadSerializer(serializers.ModelSerializer):
    payment = serializers.PrimaryKeyRelatedField(read_only=True)
    processed_by = serializers.SerializerMethodField()
    refund_pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = Refund
        fields = [
            "id", "payment", "amount", "currency",
            "reason", "status", "processed_at", "created_at",
            "processed_by", "refund_pdf_url",
        ]

    def get_processed_by(self, obj: Refund): return _user_min(obj.processed_by)
    def get_refund_pdf_url(self, obj: Refund):
        try:
            return obj.refund_pdf.url if obj.refund_pdf else None
        except Exception:
            return None


class RefundCreateSerializer(serializers.Serializer):
    payment = serializers.PrimaryKeyRelatedField(queryset=Payment.objects.all())
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    reason = serializers.CharField(max_length=160, allow_blank=True, required=False)
    confirm_immediately = serializers.BooleanField(default=True)

    def create(self, validated_data):
        request = self.context.get("request")
        processed_by = getattr(request, "user", None) if request else None
        return services.create_refund_safe(
            payment_id=validated_data["payment"].id,
            amount=validated_data["amount"],
            reason=validated_data.get("reason", ""),
            processed_by=processed_by,
            confirm_immediately=validated_data.get("confirm_immediately", True),
        )


# ===========================
# RECEIPTS
# ===========================
class ReceiptReadSerializer(serializers.ModelSerializer):
    payment = serializers.PrimaryKeyRelatedField(read_only=True)
    issuer_office = serializers.SerializerMethodField()
    issuer = serializers.SerializerMethodField()
    receipt_pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = Receipt
        fields = [
            "id", "payment", "number", "issued_at",
            "total_amount", "currency",
            "issuer_office", "issuer", "status", "notes",
            "receipt_pdf_url",
        ]

    def get_issuer_office(self, obj: Receipt): return _office_min(obj.issuer_office)
    def get_issuer(self, obj: Receipt): return _user_min(obj.issuer)
    def get_receipt_pdf_url(self, obj: Receipt):
        try:
            return obj.receipt_pdf.url if obj.receipt_pdf else None
        except Exception:
            return None


class ReceiptCreateSerializer(serializers.Serializer):
    payment = serializers.PrimaryKeyRelatedField(queryset=Payment.objects.all())
    number = serializers.CharField(max_length=40)
    issuer_office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all())
    total_amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    currency = serializers.CharField(max_length=8, default="BOB")
    notes = serializers.CharField(max_length=160, allow_blank=True, required=False)

    def create(self, validated_data):
        request = self.context.get("request")
        issuer = getattr(request, "user", None) if request else None
        build_pdf_callback = self.context.get("build_pdf_callback")

        return services.issue_receipt_safe(
            payment_id=validated_data["payment"].id,
            number=validated_data["number"],
            issuer_office_id=validated_data["issuer_office"].id,
            issuer=issuer,
            total_amount=validated_data.get("total_amount", None),
            currency=validated_data.get("currency", "BOB"),
            notes=validated_data.get("notes", ""),
            build_pdf_callback=build_pdf_callback,
        )


# ===========================
# INVOICES
# ===========================
class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = ["id", "description", "qty", "unit_price", "total", "ticket"]


class InvoiceReadSerializer(serializers.ModelSerializer):
    order = serializers.PrimaryKeyRelatedField(read_only=True)
    lines = InvoiceLineSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id", "order", "number", "issued_at",
            "status", "total_amount", "currency",
            "invoice_pdf", "lines",
        ]
# apps/ventas/serializers.py
from rest_framework import serializers
from .models import TicketAttendance, Ticket

def _office_min(office):
    if not office: return None
    return {"id": str(office.id), "code": office.code, "name": office.name}

def _user_min(u):
    if not u: return None
    return {"id": u.id, "username": u.get_username(), "full_name": getattr(u, "get_full_name", lambda: "")()}

class TicketAttendanceSerializer(serializers.ModelSerializer):
    office      = serializers.SerializerMethodField()
    recorded_by = serializers.SerializerMethodField()

    class Meta:
        model = TicketAttendance
        fields = ["outcome","presented_at","boarded_at","office","recorded_by","notes"]

    def get_office(self, o): return _office_min(o.office)
    def get_recorded_by(self, o): return _user_min(o.recorded_by)

# 👇 NUEVO: para listar tickets de una salida con asistencia
class TicketWithAttendanceSerializer(serializers.ModelSerializer):
    passenger = serializers.SerializerMethodField()
    seat      = serializers.SerializerMethodField()
    origin    = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()
    attendance = TicketAttendanceSerializer(read_only=True)

    class Meta:
        model = Ticket
        fields = [
            "id", "status", "price",
            "pasajeros", "seat",
            "origin", "destination",
            "attendance",
        ]

    def get_passenger(self, obj):
        p = obj.passenger
        return {
            "id": str(p.id),
            "full_name": f"{p.nombres} {p.apellidos or ''}".strip(),
            "document": getattr(p, "nro_doc", None),
        }

    def get_seat(self, obj):
        s = obj.seat
        return {"id": str(s.id), "number": s.number, "deck": getattr(s, "deck", None)} if s else None

    def get_origin(self, obj): return _office_min(obj.origin)
    def get_destination(self, obj): return _office_min(obj.destination)

# (lo tuyo de reportes se queda igual)
class AttendanceReportItemSerializer(serializers.Serializer):
    ticket_id   = serializers.CharField()
    passenger   = serializers.CharField()
    document    = serializers.CharField(allow_null=True)
    seat_number = serializers.IntegerField()
    bus_code    = serializers.CharField()
    origin      = serializers.CharField()
    destination = serializers.CharField()
    scheduled_at= serializers.DateTimeField()
    outcome     = serializers.CharField()
    presented_at= serializers.DateTimeField(allow_null=True)
    boarded_at  = serializers.DateTimeField(allow_null=True)

    @staticmethod
    def from_qs(qs):
        out = []
        for a in qs:
            t: Ticket = a.ticket
            p = t.passenger
            out.append({
                "ticket_id": str(t.id),
                "pasajeros": f"{p.nombres} {p.apellidos or ''}".strip(),
                "document": getattr(p, "nro_doc", None),
                "seat_number": t.seat.number if t.seat else None,
                "bus_code": t.departure.bus.code if t.departure and t.departure.bus else "",
                "origin": t.origin.code if t.origin else "",
                "destination": t.destination.code if t.destination else "",
                "scheduled_at": getattr(t.departure, "scheduled_departure_at", None),
                "outcome": a.outcome,
                "presented_at": a.presented_at,
                "boarded_at": a.boarded_at,
            })
        return out
