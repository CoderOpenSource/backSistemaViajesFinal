# operaciones/management/commands/seed_crew_members.py
from django.core.management.base import BaseCommand
from django.db import transaction
from operaciones.models import CrewMember, Office

CREW = [
    {"code": "DRV-01", "first_name": "Juan", "last_name": "Pérez", "role": CrewMember.ROLE_DRIVER},
    {"code": "DRV-02", "first_name": "Carlos", "last_name": "Rojas", "role": CrewMember.ROLE_DRIVER},
    {"code": "AST-01", "first_name": "María", "last_name": "Gómez", "role": CrewMember.ROLE_ASSISTANT},
]

class Command(BaseCommand):
    help = "Crea tripulación básica"

    @transaction.atomic
    def handle(self, *args, **options):
        office = Office.objects.first()
        if not office:
            self.stdout.write(self.style.ERROR("❌ No existen oficinas. Ejecuta seed_offices primero."))
            return

        for c in CREW:
            national_id = f"CI-{c['code']}"  # 👈 ÚNICO, DETERMINÍSTICO

            member, created = CrewMember.objects.get_or_create(
                code=c["code"],
                defaults={
                    "first_name": c["first_name"],
                    "last_name": c["last_name"],
                    "role": c["role"],
                    "office": office,
                    "national_id": national_id,
                    "active": True,
                }
            )

            if created:
                self.stdout.write(self.style.SUCCESS(f"✓ Tripulante creado: {member.code}"))
            else:
                self.stdout.write(f"• Tripulante ya existía: {member.code}")
