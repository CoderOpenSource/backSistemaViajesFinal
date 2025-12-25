# passengers/management/commands/seed_passengers.py
from django.core.management.base import BaseCommand
from django.db import transaction
from datetime import date, timedelta
from pasajeros.models import Passenger, PassengerRelation

class Command(BaseCommand):
    help = "Crea pasajeros mayores, menores y relaciones con apoderados"

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write("⏳ Creando pasajeros...")

        # -------------------------
        # 1️⃣ PASAJEROS MAYORES
        # -------------------------
        ADULTS = [
            {
                "tipo_doc": "CI",
                "nro_doc": "1000001",
                "nombres": "Carlos",
                "apellidos": "Pérez",
                "fecha_nac": date.today() - timedelta(days=30 * 365),
                "telefono": "70000001",
                "email": "carlos@example.com",
            },
            {
                "tipo_doc": "CI",
                "nro_doc": "1000002",
                "nombres": "María",
                "apellidos": "Gómez",
                "fecha_nac": date.today() - timedelta(days=28 * 365),
                "telefono": "70000002",
                "email": "maria@example.com",
            },
        ]

        adultos = []
        for a in ADULTS:
            p, created = Passenger.objects.get_or_create(
                tipo_doc=a["tipo_doc"],
                nro_doc=a["nro_doc"],
                defaults=a,
            )
            adultos.append(p)
            if created:
                self.stdout.write(self.style.SUCCESS(f"✓ Adulto creado: {p}"))
            else:
                self.stdout.write(f"• Adulto ya existía: {p}")

        # -------------------------
        # 2️⃣ PASAJEROS MENORES
        # -------------------------
        MINORS = [
            {
                "tipo_doc": "CI",
                "nro_doc": "2000001",
                "nombres": "Luis",
                "apellidos": "Pérez",
                "fecha_nac": date.today() - timedelta(days=10 * 365),
            },
            {
                "tipo_doc": "CI",
                "nro_doc": "2000002",
                "nombres": "Ana",
                "apellidos": "Gómez",
                "fecha_nac": date.today() - timedelta(days=7 * 365),
            },
        ]

        menores = []
        for m in MINORS:
            p, created = Passenger.objects.get_or_create(
                tipo_doc=m["tipo_doc"],
                nro_doc=m["nro_doc"],
                defaults=m,
            )
            menores.append(p)
            if created:
                self.stdout.write(self.style.SUCCESS(f"✓ Menor creado: {p}"))
            else:
                self.stdout.write(f"• Menor ya existía: {p}")

        # -------------------------
        # 3️⃣ RELACIONES MENOR ↔ APODERADO
        # -------------------------
        self.stdout.write("⏳ Creando relaciones de apoderados...")

        RELATIONS = [
            {
                "menor": menores[0],
                "apoderado": adultos[0],
                "parentesco": "Padre",
                "es_tutor_legal": True,
            },
            {
                "menor": menores[1],
                "apoderado": adultos[1],
                "parentesco": "Madre",
                "es_tutor_legal": True,
            },
        ]

        for r in RELATIONS:
            rel, created = PassengerRelation.objects.get_or_create(
                menor=r["menor"],
                apoderado=r["apoderado"],
                vigente_hasta=None,
                defaults={
                    "parentesco": r["parentesco"],
                    "es_tutor_legal": r["es_tutor_legal"],
                    "vigente_desde": date.today(),
                },
            )
            if created:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"✓ Relación creada: {rel.menor.nombres} ↔ {rel.apoderado.nombres}"
                    )
                )
            else:
                self.stdout.write(
                    f"• Relación ya existía: {rel.menor.nombres} ↔ {rel.apoderado.nombres}"
                )

        self.stdout.write(self.style.SUCCESS("✅ Seed de pasajeros completado"))
