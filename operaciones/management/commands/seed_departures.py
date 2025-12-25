# operaciones/management/commands/seed_departures.py
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from operaciones.models import Route, Bus, Departure

class Command(BaseCommand):
    help = "Crea salidas programadas"

    @transaction.atomic
    def handle(self, *args, **options):
        buses = list(Bus.objects.all())
        routes = list(Route.objects.all())
        now = timezone.now()

        for i, route in enumerate(routes):
            bus = buses[i % len(buses)]
            dep = Departure.objects.create(
                route=route,
                bus=bus,
                scheduled_departure_at=now + timedelta(hours=6 + i),
                status=Departure.STATUS_SCHEDULED
            )
            self.stdout.write(self.style.SUCCESS(f"✓ Salida creada: {dep}"))
