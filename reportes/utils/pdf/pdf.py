# apps/reportes/utils/pdf.py
from __future__ import annotations

import io
from datetime import date as date_cls
from decimal import Decimal
from typing import Iterable
from django.utils import timezone
from django.template import engines
from xhtml2pdf import pisa
from datetime import datetime, time, timedelta
from ventas.models import Ticket

BRAND_NAME = "Serranos del Oriente"
BRAND_COLOR = "#0a5c0a"
TEXT_COLOR = "#111111"
MUTED_COLOR = "#666666"
BORDER_COLOR = "#dddddd"


def _render_html(
    *,
    date_str: str,
    bus_code: str,
    rows: list[dict],
    total_count: int,
    total_amount: Decimal,
) -> str:
    """
    HTML simple (compatible con xhtml2pdf). Evitar flex/grid; usar tablas.
    """
    tpl = engines["django"].from_string(
        """
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <style>
    @page { size: A4; margin: 16mm; }
    body { font-family: Helvetica, Arial, sans-serif; color: {{TEXT}}; font-size: 11pt; }
    .header { background-color: {{BRAND}}; color: #fff; padding: 10pt; }
    .title { margin: 0; font-size: 14pt; }
    .small { font-size: 9pt; color: #f0f0f0; }
    table { width: 100%; border-collapse: collapse; margin-top: 10pt; }
    th, td { font-size: 10pt; border-bottom: 1pt solid {{BORDER}}; padding: 6pt 4pt; text-align: left; }
    th { background: #f7f7f7; }
    .right { text-align: right; }
    .footer { margin-top: 8pt; font-size: 9pt; color: {{MUTED}}; }
  </style>
</head>
<body>
  <div class="header">
    <div class="title">{{brand}}</div>
    <div class="small">Listado de pasajeros pagantes · Fecha: {{date}} · Bus: {{bus}}</div>
  </div>

  <table>
    <thead>
      <tr>
        <th>#</th>
        <th>Pasajero</th>
        <th>Doc</th>
        <th>Asiento</th>
        <th>Origen</th>
        <th>Destino</th>
        <th class="right">Precio</th>
        <th>Pago</th>
      </tr>
    </thead>
    <tbody>
      {% for r in rows %}
      <tr>
        <td>{{ forloop.counter }}</td>
        <td>{{ r.pasajeros }}</td>
        <td>{{ r.doc }}</td>
        <td>{{ r.seat }}</td>
        <td>{{ r.origin }}</td>
        <td>{{ r.destination }}</td>
        <td class="right">{{ r.price }}</td>
        <td>{{ r.paid_at }}</td>
      </tr>
      {% endfor %}
    </tbody>
    <tfoot>
      <tr>
        <th colspan="6" class="right">Total Bs.</th>
        <th class="right">{{ total_amount }}</th>
        <th>Total pasajeros: {{ total_count }}</th>
      </tr>
    </tfoot>
  </table>

  <div class="footer">
    Generado automáticamente por el sistema. {{brand}}.
  </div>
</body>
</html>
        """
    )
    return tpl.render(
        {
            "brand": BRAND_NAME,
            "date": date_str,
            "bus": bus_code,
            "rows": rows,
            "total_count": total_count,
            "total_amount": f"{Decimal(total_amount or 0):.2f}",
            "BRAND": BRAND_COLOR,
            "TEXT": TEXT_COLOR,
            "MUTED": MUTED_COLOR,
            "BORDER": BORDER_COLOR,
        }
    )
def build_paid_passengers_pdf_bytes(*, date_value: date_cls, bus_code: str) -> bytes:
    """
    Genera bytes PDF:
      - Tickets status=PAID
      - paid_at en el día local [date_value 00:00:00, date_value+1 00:00:00)
      - departure.bus.code == bus_code
    """
    # --- rango del día en TZ actual ---
    tz = timezone.get_current_timezone()
    start_naive = datetime.combine(date_value, time.min)   # 00:00:00
    start = timezone.make_aware(start_naive, tz)
    end = start + timedelta(days=1)

    bus_code_clean = (bus_code or "").strip()

    print("[DEBUG] Generando PDF de pasajeros pagantes")
    print(f"[DEBUG] Parámetros: fecha={date_value}, bus_code={bus_code!r} -> {bus_code_clean!r}")
    print(f"[DEBUG] TZ actual: {timezone.get_current_timezone_name()}")
    print(f"[DEBUG] Rango local de fecha: {start}  →  {end}")

    qs: Iterable[Ticket] = (
        Ticket.objects.select_related(
            "pasajeros",
            "seat",
            "origin",
            "destination",
            "departure",
            "departure__bus",
        )
        .filter(
            status=Ticket.STATUS_PAID,
            paid_at__gte=start,           # inicio de día (local)
            paid_at__lt=end,              # antes del día siguiente (local)
            departure__bus__code=bus_code_clean,
        )
        .order_by("departure__scheduled_departure_at", "seat__number")
    )

    # Debug rápido del SQL (opcional, comentar en prod)
    try:
        print("[DEBUG] SQL:", str(qs.query))
    except Exception:
        pass

    print(f"[DEBUG] Tickets encontrados: {qs.count()}")

    # Muestra de algunos tickets para validar rangos/estatus
    try:
        sample = list(
            Ticket.objects
            .filter(departure__bus__code=bus_code_clean)
            .values("id", "status", "paid_at")
            .order_by("paid_at")[:3]
        )
        print(f"[DEBUG] Muestra tickets por bus (3): {sample}")
    except Exception:
        pass

    rows: list[dict] = []
    total_amount = Decimal("0.00")

    for t in qs:
        total_amount += t.price or Decimal("0.00")

        # ✅ Mostrar nombre de oficina; si no hay, cae a code
        origin_name = getattr(t.origin, "name", None) or getattr(t.origin, "code", "")
        dest_name   = getattr(t.destination, "name", None) or getattr(t.destination, "code", "")

        rows.append(
            {
                "pasajeros": f"{t.passenger.nombres} {t.passenger.apellidos or ''}".strip(),
                "doc": f"{t.passenger.tipo_doc} {t.passenger.nro_doc}",
                "seat": getattr(t.seat, "number", t.seat_id),
                "origin": origin_name,      # 👈 ahora nombre
                "destination": dest_name,   # 👈 ahora nombre
                "price": f"{Decimal(t.price or 0):.2f}",
                "paid_at": (t.paid_at.strftime("%H:%M") if t.paid_at else "—"),
            }
        )

    print(f"[DEBUG] Total filas en el reporte: {len(rows)}")
    print(f"[DEBUG] Monto total acumulado: {total_amount}")
    if rows:
        print(f"[DEBUG] Primera fila ejemplo: {rows[0]}")

    html = _render_html(
        date_str=date_value.strftime("%Y-%m-%d"),
        bus_code=bus_code_clean,
        rows=rows,
        total_count=len(rows),
        total_amount=total_amount,
    )

    # Render → PDF
    src = io.StringIO(html)
    out = io.BytesIO()
    result: pisa.pisaDocument = pisa.CreatePDF(src, dest=out, encoding="utf-8")

    print(f"[DEBUG] Resultado xhtml2pdf: err={result.err}")
    if result.err:
        print(f"[DEBUG] Log de errores PDF: {getattr(result, 'errlog', '')}")
        raise RuntimeError("No se pudo generar el PDF del reporte (xhtml2pdf err).")

    pdf = out.getvalue()
    print(f"[DEBUG] Bytes PDF generados: {len(pdf)}")
    print(f"[DEBUG] Encabezado: {pdf[:8]!r}")  # debería empezar con b'%PDF-1.'

    if not pdf.startswith(b"%PDF-"):
        raise RuntimeError("El renderer no devolvió un PDF válido.")

    return pdf
