from __future__ import annotations

import io
from typing import Optional
from django.template import engines
from xhtml2pdf import pisa

BRAND_NAME = "Serranos del Oriente"
BRAND_COLOR = "#0a5c0a"
TEXT_COLOR = "#111111"
MUTED_COLOR = "#666666"
BORDER_COLOR = "#dddddd"

# apps/reportes/utils/pdf_manifest.py  (solo la plantilla cambia)
def _render_html_manifest(
    *,
    brand: str,
    date_str: Optional[str],
    route_title: Optional[str],
    bus_code: Optional[str],
    departure_dt_str: Optional[str],
    rows: list[dict],
) -> str:
    tpl = engines["django"].from_string(
        """
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <style>
  @page { size: A4; margin: 14mm; }
  body { font-family: Helvetica, Arial, sans-serif; color: {{TEXT}}; font-size: 8.8pt; } /* ↓ un pelín */
  .header { background-color: {{BRAND}}; color: #fff; padding: 6pt 10pt; }
  .title { margin: 0; font-size: 13pt; }
  .small { font-size: 8pt; color: #f0f0f0; }

  .route { margin-top: 6pt; font-size: 11pt; font-weight: bold; }
  .meta  { margin-top: 6pt; font-size: 9pt; }

  /* 👇 deja margen de seguridad y fuerza layout fijo */
  table { width: 98%; border-collapse: collapse; margin-top: 8pt; table-layout: fixed; }
  th, td { border-bottom: 1pt solid {{BORDER}}; padding: 2.5pt 2.5pt; text-align: left; vertical-align: top; }
  th { background: #f7f7f7; font-size: 8.8pt; }
  td { font-size: 8.8pt; }
  .center { text-align: center; }

  /* ===== EXACTAMENTE 5 columnas y suman 98% =====
     Pasajero + Doc + Seat + Check-in + Visa = 98% */
  col.c-pass { width: 39%; }  /* Pasajero */
  col.c-doc  { width: 18%; }  /* Doc */
  col.c-seat { width: 6%;  }  /* Seat (más angosto) */
  col.c-in   { width: 20%; }  /* Check-in */
  col.c-visa { width: 15%; }  /* Visa */

  td, th { word-wrap: break-word; }
  .footer { margin-top: 6pt; font-size: 8pt; color: {{MUTED}}; }
</style>
</head>
<body>
  <div class="header">
    <div class="title">{{brand}}</div>
    <div class="small">Manifiesto de embarque (visado) — antes de partir</div>
  </div>

  {% if route_title %}
  <div class="route">{{ route_title }}</div>
  {% endif %}

  <div class="meta">
    {% if date_str %}<b>Fecha:</b> {{date_str}}{% endif %}
    {% if bus_code %} &nbsp; • &nbsp; <b>Bus:</b> {{bus_code}}{% endif %}
    {% if departure_dt_str %} &nbsp; • &nbsp; <b>Salida:</b> {{departure_dt_str}}{% endif %}
  </div>

  <table>
  <colgroup>
    <col class="c-pass" />
    <col class="c-doc"  />
    <col class="c-seat" />
    <col class="c-in"   />
    <col class="c-visa" />
  </colgroup>
  <thead>
    <tr>
      <th>Pasajero</th>
      <th>Doc</th>
      <th>Seat</th>
      <th class="center">Check-in</th>
      <th class="center">Visa</th>
    </tr>
  </thead>
  <tbody>
    {% for r in rows %}
    <tr>
      <td>{{ r.pasajeros }}</td>
      <td>{{ r.doc }}</td>
      <td class="center">{{ r.seat }}</td>
      <td class="center">{{ r.presented_at }}</td>
      <td class="center">{{ r.visa_check }}</td>
    </tr>
    {% endfor %}
  </tbody>
</table>

  <div class="footer">
    Generado automáticamente por el sistema. {{brand}}.
  </div>
</body>
</html>
        """
    )
    return tpl.render({
        "brand": brand or BRAND_NAME,
        "date_str": date_str,
        "route_title": route_title,
        "bus_code": bus_code,
        "departure_dt_str": departure_dt_str,
        "rows": rows,
        "BRAND": BRAND_COLOR,
        "TEXT": TEXT_COLOR,
        "MUTED": MUTED_COLOR,
        "BORDER": BORDER_COLOR,
    })

def build_boarding_manifest_pdf_bytes(
    *,
    rows_from_service: list[dict],
    # meta opcional
    date_str: str | None = None,
    route_name: str | None = None,        # si te lo dan directo
    bus_code: str | None = None,
    departure_dt_str: str | None = None,
    brand: str | None = None,
) -> bytes:
    # Si no viene route_name, lo derivamos del primer registro: "Origen → Destino"
    route_title = route_name
    if not route_title and rows_from_service:
        try:
            o = rows_from_service[0].get("origin") or ""
            d = rows_from_service[0].get("destination") or ""
            if o or d:
                route_title = f"{o} → {d}"
        except Exception:
            route_title = None

    html = _render_html_manifest(
        brand=brand or BRAND_NAME,
        date_str=date_str,
        route_title=route_title,   # 👈 ahora título arriba
        bus_code=bus_code,
        departure_dt_str=departure_dt_str,
        rows=rows_from_service,
    )

    src = io.StringIO(html)
    out = io.BytesIO()
    result: pisa.pisaDocument = pisa.CreatePDF(src, dest=out, encoding="utf-8")
    if result.err:
        raise RuntimeError("No se pudo generar el PDF del manifiesto (xhtml2pdf err).")

    pdf = out.getvalue()
    if not pdf.startswith(b"%PDF-"):
        raise RuntimeError("Renderer no devolvió un PDF válido.")
    return pdf
