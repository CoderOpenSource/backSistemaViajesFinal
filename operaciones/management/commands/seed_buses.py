# operaciones/management/commands/seed_buses.py
from django.core.management.base import BaseCommand
from django.db import transaction
from operaciones.models import Bus

BUSES = [
    {"code": "BUS-01", "model": "Marcopolo G7", "year": 2019, "plate": "1234ABC", "chassis_number": "CHS-0001", "capacity": 44},
    {"code": "BUS-02", "model": "Irizar i6", "year": 2021, "plate": "5678DEF", "chassis_number": "CHS-0002", "capacity": 48},
    {"code": "BUS-03", "model": "Volvo 9800", "year": 2020, "plate": "9012GHI", "chassis_number": "CHS-0003", "capacity": 46},
]

class Command(BaseCommand):
    help = "Crea buses iniciales"

    @transaction.atomic
    def handle(self, *args, **options):
        for b in BUSES:
            bus, created = Bus.objects.get_or_create(
                code=b["code"],
                defaults=b
            )
            if created:
                self.stdout.write(self.style.SUCCESS(f"✓ Bus creado: {bus.code}"))
            else:
                self.stdout.write(f"• Bus ya existía: {bus.code}")
