# apps/reportes/utils/pdf_minors.py
from __future__ import annotations

import io
from decimal import Decimal
from typing import Iterable, List, Dict, Any
from django.template import engines
from xhtml2pdf import pisa

BRAND_NAME = "Serranos del Oriente"
BRAND_COLOR = "#0a5c0a"
TEXT_COLOR = "#111111"
MUTED_COLOR = "#666666"
BORDER_COLOR = "#dddddd"


def _normalize_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normaliza las claves esperadas para el PDF.
    Espera dicts con:
      - minor_full_name, minor_tipo_doc, minor_doc
      - guardian_full_name, guardian_relation
      - defensoria_form_number
      - seat, deck, origin, destination, bus, departure_datetime
    """
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "minor": r.get("minor_full_name") or "",
            "doc": f"{(r.get('minor_tipo_doc') or '').strip()} {(r.get('minor_doc') or '').strip()}".strip(),
            "guardian": r.get("guardian_full_name") or "—",
            "relation": r.get("guardian_relation") or "—",
            "form": r.get("defensoria_form_number") or "—",
            "seat": r.get("seat", "—"),
            "deck": r.get("deck", "—"),
            "origin": r.get("origin", "—"),
            "destination": r.get("destination", "—"),
            "bus": r.get("bus", "—"),
            "when": getattr(r.get("departure_datetime"), "strftime", lambda *_: "—")("%Y-%m-%d %H:%M") if r.get("departure_datetime") else "—",
        })
    return out


def _render_html(
    *,
    date_str: str,
    bus_code: str | None,
    rows: List[Dict[str, Any]],
    total_count: int,
) -> str:
    """
    HTML para xhtml2pdf (evitar flex/grid; usa tablas).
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
    <div class="small">Listado de menores viajantes · Fecha: {{date}} · Bus: {{bus}}</div>
  </div>

  <table>
    <thead>
      <tr>
        <th>#</th>
        <th>Menor</th>
        <th>Doc</th>
        <th>Responsable</th>
        <th>Parentesco</th>
        <th>Nº Defensoría</th>
        <th>Asiento</th>
        <th>Origen</th>
        <th>Destino</th>
      </tr>
    </thead>
    <tbody>
      {% for r in rows %}
      <tr>
        <td>{{ forloop.counter }}</td>
        <td>{{ r.minor }}</td>
        <td>{{ r.doc }}</td>
        <td>{{ r.guardian }}</td>
        <td>{{ r.relation }}</td>
        <td>{{ r.form }}</td>
        <td>{{ r.seat }}{% if r.deck %} ({{ r.deck }}){% endif %}</td>
        <td>{{ r.origin }}</td>
        <td>{{ r.destination }}</td>
      </tr>
      {% endfor %}
    </tbody>
    <tfoot>
      <tr>
        <th colspan="8" class="right">Total menores</th>
        <th>{{ total_count }}</th>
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
            "bus": (bus_code or "—"),
            "rows": rows,
            "total_count": total_count,
            "BRAND": BRAND_COLOR,
            "TEXT": TEXT_COLOR,
            "MUTED": MUTED_COLOR,
            "BORDER": BORDER_COLOR,
        }
    )


def build_minors_pdf_bytes(
    *,
    date_str: str,
    bus_code: str | None,
    rows_from_service: Iterable[Dict[str, Any]],
) -> bytes:
    """
    Construye el PDF del reporte de menores a partir de las 'rows' del service
    (p.ej. salida de build_minor_rows_with_permanent_guardian(...)).
    """
    rows = _normalize_rows(rows_from_service)
    html = _render_html(
        date_str=date_str,
        bus_code=bus_code,
        rows=rows,
        total_count=len(rows),
    )

    src = io.StringIO(html)
    out = io.BytesIO()
    result: pisa.pisaDocument = pisa.CreatePDF(src, dest=out, encoding="utf-8")
    if result.err:
        raise RuntimeError("No se pudo generar el PDF de menores (xhtml2pdf error).")

    pdf = out.getvalue()
    if not pdf.startswith(b"%PDF-"):
        raise RuntimeError("El renderer no devolvió un PDF válido.")
    return pdf
