# apps/reportes/utils/pdf_present_not_boarded.py
from __future__ import annotations

import io
from datetime import date as date_cls
from decimal import Decimal

from django.template import engines
from xhtml2pdf import pisa

BRAND_NAME = "Serranos del Oriente"
BRAND_COLOR = "#0a5c0a"
TEXT_COLOR = "#111111"
MUTED_COLOR = "#666666"
BORDER_COLOR = "#dddddd"


def _render_html_present_not_boarded(
    *,
    date_str: str,
    bus_code: str | None,
    rows: list[dict],
    total_count: int,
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
    <div class="small">
      Presentes que NO abordaron · Fecha: {{date}} · Bus: {{bus}}
    </div>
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
        <th>Check-in</th>
        <th>Abordó</th>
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
        <td>{{ r.presented_at }}</td>
        <td>{{ r.boarded_at }}</td>
      </tr>
      {% endfor %}
    </tbody>
    <tfoot>
      <tr>
        <th colspan="6" class="right">Total pasajeros:</th>
        <th colspan="2">{{ total_count }}</th>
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
            "bus": bus_code or "Todos",
            "rows": rows,
            "total_count": total_count,
            "BRAND": BRAND_COLOR,
            "TEXT": TEXT_COLOR,
            "MUTED": MUTED_COLOR,
            "BORDER": BORDER_COLOR,
        }
    )


def build_present_not_boarded_pdf_bytes(
    *,
    date_str: str,
    bus_code: str | None,
    # Espera filas ya armadas desde el service/serializer
    rows_from_service: list[dict],
) -> bytes:
    """
    Genera bytes PDF para 'Presentes que NO abordaron'.
    rows_from_service: dicts con llaves:
      pasajeros, doc, seat, origin, destination, presented_at (HH:MM), boarded_at (—)
    """
    html = _render_html_present_not_boarded(
        date_str=date_str,
        bus_code=bus_code,
        rows=rows_from_service,
        total_count=len(rows_from_service),
    )
    src = io.StringIO(html)
    out = io.BytesIO()
    result: pisa.pisaDocument = pisa.CreatePDF(src, dest=out, encoding="utf-8")
    if result.err:
        raise RuntimeError("No se pudo generar el PDF (present-not-boarded).")
    pdf = out.getvalue()
    if not pdf.startswith(b"%PDF-"):
        raise RuntimeError("Renderer no devolvió un PDF válido.")
    return pdf
