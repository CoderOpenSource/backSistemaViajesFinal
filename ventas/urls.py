# apps/ventas/urls.py
from rest_framework.routers import DefaultRouter
from .views import (
    OrderViewSet,
    TicketViewSet,
    PaymentViewSet,
    PaymentMethodViewSet,
    RefundViewSet,
    ReceiptViewSet,
    InvoiceViewSet,
    BoardingViewSet,           # 👈 embarque (present / board / close)
    AttendanceReportsViewSet,  # 👈 reportes de asistencia
    DepartureViewSet,          # 👈 tickets por salida
)

router = DefaultRouter()
router.register(r"orders", OrderViewSet, basename="order")
router.register(r"tickets", TicketViewSet, basename="ticket")
router.register(r"payment-methods", PaymentMethodViewSet, basename="paymentmethod")
router.register(r"payments", PaymentViewSet, basename="payment")
router.register(r"refunds", RefundViewSet, basename="refund")
router.register(r"receipts", ReceiptViewSet, basename="receipt")
router.register(r"invoices", InvoiceViewSet, basename="invoice")
router.register(r"boarding", BoardingViewSet, basename="boarding")                 # nuevo
router.register(r"attendance-reportes", AttendanceReportsViewSet, basename="reportes") # nuevo
router.register(r"departures", DepartureViewSet, basename="departure")             # nuevo

urlpatterns = router.urls
