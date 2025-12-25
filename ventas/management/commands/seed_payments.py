from django.core.management.base import BaseCommand
from ventas.models import PaymentMethod

class Command(BaseCommand):
    help = "Crea métodos de pago iniciales"

    def handle(self, *args, **kwargs):
        data = [
            {"code": "CASH", "name": "Efectivo"},
            {"code": "CARD", "name": "Tarjeta"},
            {"code": "QR",   "name": "Pago QR"},
        ]
        for d in data:
            obj, created = PaymentMethod.objects.update_or_create(code=d["code"], defaults=d)
            if created:
                self.stdout.write(self.style.SUCCESS(f"✓ Creado {obj}"))
            else:
                self.stdout.write(self.style.WARNING(f"• Existía {obj}, actualizado"))
