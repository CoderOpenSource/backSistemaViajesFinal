# operaciones/management/commands/seed_driver_licenses.py
from django.core.management.base import BaseCommand
from django.db import transaction
from datetime import date, timedelta
from operaciones.models import CrewMember, DriverLicense

class Command(BaseCommand):
    help = "Crea licencias vigentes para choferes"

    @transaction.atomic
    def handle(self, *args, **options):
        for driver in CrewMember.objects.filter(role="DRIVER"):
            lic, created = DriverLicense.objects.get_or_create(
                crew_member=driver,
                number=f"LIC-{driver.code}",
                defaults={
                    "category": "C",
                    "issued_at": date.today() - timedelta(days=365),
                    "expires_at": date.today() + timedelta(days=365),
                    "active": True,
                }
            )
            if created:
                self.stdout.write(self.style.SUCCESS(f"✓ Licencia creada para {driver.code}"))
