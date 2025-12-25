# operaciones/management/commands/seed_departure_assignments.py
from django.core.management.base import BaseCommand
from django.db import transaction
from operaciones.models import Departure, CrewMember, DepartureAssignment

class Command(BaseCommand):
    help = "Asigna tripulación a salidas"

    @transaction.atomic
    def handle(self, *args, **options):
        drivers = list(
            CrewMember.objects.filter(
                role=CrewMember.ROLE_DRIVER,
                active=True
            )
        )
        assistants = list(
            CrewMember.objects.filter(
                role=CrewMember.ROLE_ASSISTANT,
                active=True
            )
        )

        if not drivers:
            self.stdout.write(self.style.ERROR("❌ No hay DRIVERS. Ejecuta seed_crew_members."))
            return

        for dep in Departure.objects.all():
            # DRIVER
            DepartureAssignment.objects.get_or_create(
                departure=dep,
                role=DepartureAssignment.ROLE_DRIVER,
                slot=1,
                defaults={
                    "crew_member": drivers[0],
                }
            )

            # ASSISTANT (opcional)
            if assistants:
                DepartureAssignment.objects.get_or_create(
                    departure=dep,
                    role=DepartureAssignment.ROLE_ASSISTANT,
                    slot=1,
                    defaults={
                        "crew_member": assistants[0],
                    }
                )

            self.stdout.write(self.style.SUCCESS(f"✓ Tripulación asignada a salida {dep.id}"))
