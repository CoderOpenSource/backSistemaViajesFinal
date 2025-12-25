# operaciones/management/commands/seed_seats.py
from django.core.management.base import BaseCommand
from django.db import transaction
from operaciones.models import Bus, Seat

class Command(BaseCommand):
    help = "Genera asientos físicos para cada bus"

    @transaction.atomic
    def handle(self, *args, **options):
        total = 0
        for bus in Bus.objects.all():
            for n in range(1, bus.capacity + 1):
                seat, created = Seat.objects.get_or_create(
                    bus=bus,
                    number=n,
                    defaults={
                        "deck": 1,
                        "kind": Seat.KIND_NORMAL,
                        "active": True,
                    }
                )
                if created:
                    total += 1
            self.stdout.write(self.style.SUCCESS(f"✓ Asientos creados para {bus.code}"))
        self.stdout.write(self.style.SUCCESS(f"Asientos totales: {total}"))
