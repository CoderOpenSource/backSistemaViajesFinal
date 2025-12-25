# apps/ventas/management/commands/seed_sales.py
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from decimal import Decimal
import random

from ventas.models import (
    PaymentMethod, Order, Ticket, Payment, Receipt, TicketAttendance
)
from operaciones.models import Departure, Seat, Office
from pasajeros.models import Passenger
from django.contrib.auth import get_user_model

User = get_user_model()
PRICE = Decimal("50.00")


class Command(BaseCommand):
    help = "Crea datos de ventas (orders, tickets, pagos, asistencia) para demo"

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Elimina ventas anteriores antes de sembrar"
        )

    @transaction.atomic
    def handle(self, *args, **options):
        reset = options["reset"]

        if reset:
            self.stdout.write("🧹 Limpiando ventas anteriores...")
            TicketAttendance.objects.all().delete()
            Receipt.objects.all().delete()
            Payment.objects.all().delete()
            Ticket.objects.all().delete()
            Order.objects.all().delete()
            self.stdout.write(self.style.WARNING("⚠ Ventas eliminadas"))

        self.stdout.write("⏳ Iniciando seed de ventas...")

        departures = list(Departure.objects.all()[:5])
        if not departures:
            self.stdout.write(self.style.ERROR("❌ No hay departures"))
            return

        passengers = list(Passenger.objects.filter(activo=True))
        users = list(User.objects.all())
        offices = list(Office.objects.filter(active=True))
        seller = users[0]

        pm_cash, _ = PaymentMethod.objects.get_or_create(
            code="CASH", defaults={"name": "Efectivo"}
        )
        pm_qr, _ = PaymentMethod.objects.get_or_create(
            code="QR", defaults={"name": "QR"}
        )
        methods = [pm_cash, pm_qr]

        orders_created = 0
        tickets_created = 0

        for dep in departures:
            # 👇 SOLO ASIENTOS LIBRES PARA ESE DEPARTURE
            used_seat_ids = set(
                Ticket.objects.filter(departure=dep)
                .values_list("seat_id", flat=True)
            )

            seats = list(
                Seat.objects.filter(bus=dep.bus, active=True)
                .exclude(id__in=used_seat_ids)
                .order_by("number")
            )
            random.shuffle(seats)

            for _ in range(10):
                if not seats:
                    break

                seat = seats.pop()
                passenger = random.choice(passengers)
                origin = dep.route.origin
                destination = dep.route.destination
                office = random.choice(offices)
                paid_at = timezone.now()

                order = Order.objects.create(
                    buyer_name=f"{passenger.nombres} {passenger.apellidos or ''}".strip(),
                    buyer_doc=passenger.nro_doc,
                    departure=dep,
                    origin=origin,
                    destination=destination,
                    office_sold=office,
                    seller=seller,
                )
                orders_created += 1

                ticket = Ticket.objects.create(
                    order=order,
                    passenger=passenger,
                    departure=dep,
                    seat=seat,
                    origin=origin,
                    destination=destination,
                    office_sold=office,
                    seller=seller,
                    price=PRICE,
                    status=Ticket.STATUS_PAID,
                    paid_at=paid_at,
                )
                tickets_created += 1

                if passenger.es_menor:
                    rel = passenger.relaciones_como_menor.first()
                    if rel:
                        ticket.guardian = rel.apoderado
                        ticket.guardian_relation = rel.parentesco
                        ticket.save(update_fields=["guardian", "guardian_relation"])

                payment = Payment.objects.create(
                    order=order,
                    method=random.choice(methods),
                    amount=PRICE,
                    currency="BOB",
                    status=Payment.STATUS_CONFIRMED,
                    office=office,
                    cashier=seller,
                    paid_at=paid_at,
                )

                Receipt.objects.create(
                    payment=payment,
                    number=f"REC-{order.id.hex[:8]}",
                    total_amount=PRICE,
                    currency="BOB",
                    issuer_office=office,
                    issuer=seller,
                )

                att = TicketAttendance.objects.create(
                    ticket=ticket,
                    office=origin,
                    recorded_by=seller,
                )
                att.mark_present(when=paid_at)

                order.recompute_totals()

        self.stdout.write(
            self.style.SUCCESS(
                f"✅ Seed ventas completo: {orders_created} orders, {tickets_created} tickets"
            )
        )
