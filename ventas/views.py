# apps/ventas/views.py
from __future__ import annotations

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, permissions, status
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db import transaction
from django.utils import timezone
from usuarios.permissions import IsAdmin
from correo.utils.email_utils import enviar_correo_pago
from .models import Ticket, Payment, PaymentMethod, Refund, Receipt, Order, Invoice
from .serializers import (
    # Orders
    OrderReadSerializer, OrderCreateSerializer,
    # Tickets
    TicketReadSerializer,
    # Payments
    PaymentReadSerializer, PaymentCreateSerializer, PaymentConfirmSerializer,
    PaymentMethodSerializer,
    # Refunds
    RefundReadSerializer, RefundCreateSerializer,
    # Receipts
    ReceiptReadSerializer, ReceiptCreateSerializer,
    # Invoices
    InvoiceReadSerializer,
)
from . import services

# 👇 NUEVOS IMPORTS para recibo + PDF
from .services import issue_receipt_safe
from .utils.pdf_receipts import generate_receipt_pdf


# =========================
# Permisos base
# =========================
class AdminWriteAuthenticatedReadMixin:
    permission_classes = [permissions.IsAuthenticated]

    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [permissions.IsAuthenticated()]
        return [IsAdmin()]


# =========================
# ORDERS (Order + Tickets)
# =========================
class OrderViewSet(AdminWriteAuthenticatedReadMixin, viewsets.GenericViewSet):
    """
    - GET  /api/ventas/orders/
    - GET  /api/ventas/orders/{id}/
    - POST /api/ventas/orders/
    """
    queryset = (
        Order.objects
        .select_related("departure", "office_sold", "seller")
        .prefetch_related("tickets__seat", "tickets__passenger", "tickets__guardian")
        .all()
    )

    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "status": ["exact"],
        "departure": ["exact"],
        "office_sold": ["exact"],
        "seller": ["exact"],
        "created_at": ["date__gte", "date__lte", "gte", "lte"],
    }
    # buscar por comprador (titular)
    search_fields = ["buyer_name", "buyer_doc"]
    ordering_fields = ["created_at", "total_amount", "paid_amount", "status"]
    ordering = ["-created_at"]

    def get_serializer_class(self):
        return OrderCreateSerializer if self.action == "create" else OrderReadSerializer

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        return Response(OrderReadSerializer(qs, many=True).data)

    def retrieve(self, request, pk=None):
        obj = self.get_queryset().get(pk=pk)
        return Response(OrderReadSerializer(obj).data)

    def create(self, request):
        ser = OrderCreateSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        return Response(OrderReadSerializer(obj).data, status=status.HTTP_201_CREATED)


# =========================
# TICKETS
# =========================
class TicketViewSet(AdminWriteAuthenticatedReadMixin, viewsets.GenericViewSet):
    """
    - GET  /api/ventas/tickets/
    - GET  /api/ventas/tickets/{id}/
    - POST /api/ventas/tickets/{id}/cancel/
    - POST /api/ventas/tickets/{id}/no_show/
    """
    queryset = (
        Ticket.objects.select_related(
            "order",
            "pasajeros", "guardian",
            "departure", "departure__route", "departure__bus",
            "seat", "origin", "destination",
            "office_sold", "seller",
        ).all()
    )

    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "status": ["exact"],
        "departure": ["exact"],
        "seat": ["exact"],
        "origin": ["exact"],
        "destination": ["exact"],
        "office_sold": ["exact"],
        "seller": ["exact"],
        "created_at": ["date__gte", "date__lte", "gte", "lte"],
        "paid_at": ["isnull", "date__gte", "date__lte", "gte", "lte"],
        "price": ["gte", "lte", "exact"],
    }
    search_fields = [
        "passenger__nombres", "passenger__apellidos", "passenger__nro_doc",
        "guardian__nombres", "guardian__apellidos", "guardian__nro_doc",
        "origin__name", "destination__name", "departure__route__name",
    ]
    ordering_fields = ["created_at", "paid_at", "price", "status", "departure", "origin", "destination"]
    ordering = ["-created_at"]

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        return Response(TicketReadSerializer(qs, many=True).data)

    def retrieve(self, request, pk=None):
        obj = self.get_queryset().get(pk=pk)
        return Response(TicketReadSerializer(obj).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        ticket = services.cancel_ticket_safe(ticket_id=pk)
        return Response(TicketReadSerializer(ticket).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="no_show")
    def no_show(self, request, pk=None):
        ticket = services.mark_no_show_safe(ticket_id=pk)
        return Response(TicketReadSerializer(ticket).data, status=status.HTTP_200_OK)


# =========================
# PAYMENT METHODS
# =========================
class PaymentMethodViewSet(AdminWriteAuthenticatedReadMixin, viewsets.ModelViewSet):
    queryset = PaymentMethod.objects.all()
    serializer_class = PaymentMethodSerializer
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["code", "name"]
    ordering_fields = ["code", "name"]
    ordering = ["code"]


class PaymentViewSet(AdminWriteAuthenticatedReadMixin, viewsets.GenericViewSet):
    """
    - GET  /api/ventas/payments/
    - GET  /api/ventas/payments/{id}/
    - POST /api/ventas/payments/
    - POST /api/ventas/payments/confirm/
    """
    queryset = Payment.objects.select_related("order", "method", "office", "cashier").all()

    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "status": ["exact"],
        "method": ["exact"],
        "order": ["exact"],
        "created_at": ["date__gte", "date__lte", "gte", "lte"],
    }
    search_fields = ["transaction_id"]
    ordering_fields = ["created_at", "amount", "status"]
    ordering = ["-created_at"]

    def get_serializer_class(self):
        return PaymentCreateSerializer if self.action == "create" else PaymentReadSerializer

    # ----------------------------
    # Util interno: notificar pago
    # ----------------------------
    def _notify_payment(self, pay: Payment) -> None:
        """
        Post-commit: emitir recibo (idempotente), generar PDF en Cloudinary,
        y enviar correo con link del PDF.
        """
        if pay.status != Payment.STATUS_CONFIRMED:
            print("⚠️ Pago no confirmado, no se envía correo")
            return

        order = pay.order

        # email del comprador (robusto)
        correo = (
            getattr(getattr(order, "buyer", None), "email", None)
            or getattr(order, "buyer_email", None)
            or getattr(order, "contact_email", None)
            or getattr(pay, "email", None)
        )
        if not correo:
            print("⚠️ No hay correo disponible para enviar")
            return

        fecha = timezone.localtime(pay.paid_at).strftime("%Y-%m-%d %H:%M") if pay.paid_at else timezone.localtime().strftime("%Y-%m-%d %H:%M")
        metodo = getattr(pay.method, "name", None) or pay.method.code
        nro_boleto = getattr(order, "ticket_number", None) or getattr(order, "code", None)

        print(f"✅ Agendando emisión de recibo + PDF + correo a {correo} por pago {pay.id}")

        def _post_commit():
            try:
                # 1) Emitir recibo (idempotente). Si no pasamos number, se genera.
                rec = issue_receipt_safe(
                    payment_id=str(pay.id),
                    number=None,
                    issuer_office_id=(pay.office_id or pay.order.office_sold_id),
                    issuer=(pay.cashier or pay.order.seller),
                )
                print(f"🧾 Recibo emitido: {rec.number}")

                # 2) Asegurar PDF en Cloudinary (URL en rec.receipt_pdf)
                receipt_url = getattr(rec.receipt_pdf, "url", None) or str(rec.receipt_pdf) or None
                if not receipt_url:
                    rec = generate_receipt_pdf(rec)
                    receipt_url = getattr(rec.receipt_pdf, "url", None) or str(rec.receipt_pdf)
                print(f"📄 PDF listo: {receipt_url}")

                # 3) Enviar correo (con link del PDF)
                print(f"🚀 Enviando correo a {correo} ...")
                enviar_correo_pago(
                    correo=correo,
                    monto=float(pay.amount),
                    metodo=metodo,
                    fecha=fecha,
                    nro_boleto=nro_boleto,
                    receipt_url=receipt_url,   # 👈 importante
                )
                print(f"✅ Correo enviado a {correo}")

            except Exception as e:
                import logging
                logging.getLogger(__name__).exception("Side-effects post pago fallaron")
                print(f"❌ Error en side-effects: {e}")

        # Ejecutar solo tras commit del Payment
        transaction.on_commit(_post_commit)

    # -------------
    # List / Detail
    # -------------
    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        return Response(PaymentReadSerializer(qs, many=True).data)

    def retrieve(self, request, pk=None):
        obj = self.get_queryset().get(pk=pk)
        return Response(PaymentReadSerializer(obj).data)

    # -------------
    # Create
    # -------------
    def create(self, request):
        ser = PaymentCreateSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        obj: Payment = ser.save()
        self._notify_payment(obj)
        return Response(PaymentReadSerializer(obj).data, status=status.HTTP_201_CREATED)

    # -------------
    # Confirm
    # -------------
    @action(detail=False, methods=["post"])
    def confirm(self, request):
        ser = PaymentConfirmSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        obj: Payment = ser.save()
        self._notify_payment(obj)
        return Response(PaymentReadSerializer(obj).data, status=status.HTTP_200_OK)


# =========================
# REFUNDS
# =========================
class RefundViewSet(AdminWriteAuthenticatedReadMixin, viewsets.GenericViewSet):
    """
    - GET  /api/ventas/refunds/
    - GET  /api/ventas/refunds/{id}/
    - POST /api/ventas/refunds/
    """
    queryset = Refund.objects.select_related("payment", "processed_by").all()
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "status": ["exact"],
        "payment": ["exact"],
        "created_at": ["date__gte", "date__lte", "gte", "lte"],
    }
    search_fields = ["reason"]
    ordering_fields = ["created_at", "amount", "status"]
    ordering = ["-created_at"]

    def get_serializer_class(self):
        return RefundCreateSerializer if self.action == "create" else RefundReadSerializer

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        return Response(RefundReadSerializer(qs, many=True).data)

    def retrieve(self, request, pk=None):
        obj = self.get_queryset().get(pk=pk)
        return Response(RefundReadSerializer(obj).data)

    def create(self, request):
        ser = RefundCreateSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        return Response(RefundReadSerializer(obj).data, status=status.HTTP_201_CREATED)


# =========================
# RECEIPTS
# =========================
class ReceiptViewSet(AdminWriteAuthenticatedReadMixin, viewsets.GenericViewSet):
    """
    - GET  /api/ventas/receipts/
    - GET  /api/ventas/receipts/{id}/
    - POST /api/ventas/receipts/
    """
    queryset = Receipt.objects.select_related("payment", "issuer_office", "issuer").all()
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "status": ["exact"],
        "issuer_office": ["exact"],
        "issued_at": ["date__gte", "date__lte", "gte", "lte"],
    }

    search_fields = ["number", "notes"]
    ordering_fields = ["issued_at", "number", "total_amount"]
    ordering = ["-issued_at"]

    def get_serializer_class(self):
        return ReceiptCreateSerializer if self.action == "create" else ReceiptReadSerializer

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        return Response(ReceiptReadSerializer(qs, many=True).data)

    def retrieve(self, request, pk=None):
        obj = self.get_queryset().get(pk=pk)
        return Response(ReceiptReadSerializer(obj).data)

    def create(self, request):
        ser = ReceiptCreateSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        return Response(ReceiptReadSerializer(obj).data, status=status.HTTP_201_CREATED)


# =========================
# INVOICES (solo lectura)
# =========================
class InvoiceViewSet(AdminWriteAuthenticatedReadMixin, viewsets.ReadOnlyModelViewSet):
    """
    - GET  /api/ventas/invoices/
    - GET  /api/ventas/invoices/{id}/
    """
    queryset = Invoice.objects.select_related("order").prefetch_related("lines").all()
    serializer_class = InvoiceReadSerializer

    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = {
        "status": ["exact"],
        "order": ["exact"],
        "issued_at": ["date__gte", "date__lte", "gte", "lte"],
    }
    search_fields = ["number"]
    ordering_fields = ["issued_at", "total_amount", "status"]
    ordering = ["-issued_at"]
# apps/ventas/views.py
from rest_framework import viewsets, permissions, decorators, response, status
from django.utils.dateparse import parse_date
from django.core.exceptions import ValidationError

from . import services
from .serializers import (
    TicketAttendanceSerializer,
    AttendanceReportItemSerializer,
    TicketWithAttendanceSerializer,   # 👈 NUEVO: lista tickets + asistencia
)

# ============= Embarque (acciones sobre asistencia) =============
class BoardingViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @decorators.action(detail=True, methods=["post"], url_path="present")
    def present(self, request, pk=None):
        try:
            office_id = request.data.get("office_id")
            att = services.mark_ticket_present_safe(ticket_id=pk, office_id=office_id, by_user=request.user)
            return response.Response({"ok": True, "attendance": TicketAttendanceSerializer(att).data})
        except ValidationError as e:
            return response.Response({"detail": e.message}, status=status.HTTP_400_BAD_REQUEST)

    @decorators.action(detail=True, methods=["post"], url_path="board")
    def board(self, request, pk=None):
        try:
            att = services.mark_ticket_boarded_safe(ticket_id=pk, by_user=request.user)
            return response.Response({"ok": True, "attendance": TicketAttendanceSerializer(att).data})
        except ValidationError as e:
            return response.Response({"detail": e.message}, status=status.HTTP_400_BAD_REQUEST)

    @decorators.action(detail=False, methods=["post"], url_path="close")
    def close(self, request):
        dep_id = request.data.get("departure_id")
        if not dep_id:
            return response.Response({"detail": "Falta 'departure_id'."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            n = services.close_boarding_for_departure_safe(departure_id=dep_id, by_user=request.user)
            return response.Response({"ok": True, "no_show_marked": n})
        except ValidationError as e:
            return response.Response({"detail": e.message}, status=status.HTTP_400_BAD_REQUEST)


# ============= Tickets por salida (para pantalla de embarque) =============
class DepartureViewSet(viewsets.ViewSet):
    """
    GET /api/departures/{departure_id}/tickets/
    """
    permission_classes = [permissions.IsAuthenticated]

    @decorators.action(detail=True, methods=["get"], url_path="tickets")
    def tickets(self, request, pk=None):
        qs = services.list_tickets_for_departure(pk)
        data = TicketWithAttendanceSerializer(qs, many=True).data
        return response.Response({"count": len(data), "items": data})


# ============= Reportes (apersonados / no-show) =============
class AttendanceReportsViewSet(viewsets.ViewSet):
    """
    GET /api/attendance-reportes/present/?date=YYYY-MM-DD&bus=BUS-CODE
    GET /api/attendance-reportes/no-show/?date=YYYY-MM-DD&bus=BUS-CODE
    """
    permission_classes = [permissions.IsAuthenticated]

    def _parse_params(self, request):
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")
        d = parse_date(date_s) if date_s else None
        if not d:
            return None, None, response.Response(
                {"detail": "Parámetro 'date' requerido (YYYY-MM-DD)."},
                status=status.HTTP_400_BAD_REQUEST
            )
        return d, bus_code, None

    @decorators.action(detail=False, methods=["get"], url_path="present")
    def present(self, request):
        d, bus_code, err = self._parse_params(request)
        if err: return err
        qs = services.list_present_attendances(d, bus_code)
        data = AttendanceReportItemSerializer.from_qs(qs)
        return response.Response({"count": len(data), "items": data})

    @decorators.action(detail=False, methods=["get"], url_path="no-show")
    def no_show(self, request):
        d, bus_code, err = self._parse_params(request)
        if err: return err
        qs = services.list_no_show_attendances(d, bus_code)
        data = AttendanceReportItemSerializer.from_qs(qs)
        return response.Response({"count": len(data), "items": data})
