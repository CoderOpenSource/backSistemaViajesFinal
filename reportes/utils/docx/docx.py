from __future__ import annotations

import io
from datetime import date as date_cls, datetime, time, timedelta
from decimal import Decimal
from typing import Iterable

from django.utils import timezone

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.shared import OxmlElement, qn

from ventas.models import Ticket

BRAND_NAME   = "Serranos del Oriente"
BRAND_COLOR  = "0a5c0a"  # hex sin '#'
TEXT_COLOR   = "111111"
MUTED_COLOR  = "666666"
BORDER_GRAY  = "DDDDDD"

def _cell_shade(cell, hex_color: str):
    """
    Aplica fondo a una celda (hex sin '#', p.ej. '0a5c0a').
    """
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_color.upper())
    tcPr.append(shd)

def _px(docx_color_hex: str) -> RGBColor:
    """ '#RRGGBB' o 'RRGGBB' -> RGBColor """
    h = docx_color_hex[1:] if docx_color_hex.startswith("#") else docx_color_hex
    return RGBColor.from_string(h.upper())

def build_paid_passengers_docx_bytes(*, date_value: date_cls, bus_code: str) -> bytes:
    """
    Genera bytes .docx:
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

    print("[DEBUG] Generando DOCX de pasajeros pagantes")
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
            paid_at__gte=start,
            paid_at__lt=end,
            departure__bus__code=bus_code_clean,
        )
        .order_by("departure__scheduled_departure_at", "seat__number")
    )

    try:
        print("[DEBUG] SQL:", str(qs.query))
    except Exception:
        pass

    count = qs.count()
    print(f"[DEBUG] Tickets encontrados: {count}")

    rows: list[dict] = []
    total_amount = Decimal("0.00")

    for t in qs:
        total_amount += t.price or Decimal("0.00")
        origin_name = getattr(t.origin, "name", None) or getattr(t.origin, "code", "")
        dest_name   = getattr(t.destination, "name", None) or getattr(t.destination, "code", "")

        rows.append(
            {
                "pasajeros": f"{t.passenger.nombres} {t.passenger.apellidos or ''}".strip(),
                "doc": f"{t.passenger.tipo_doc} {t.passenger.nro_doc}",
                "seat": getattr(t.seat, "number", t.seat_id),
                "origin": origin_name,
                "destination": dest_name,
                "price": f"{Decimal(t.price or 0):.2f}",
                "paid_at": (t.paid_at.strftime("%H:%M") if t.paid_at else "—"),
            }
        )

    # ===================== Construcción del DOCX =====================
    doc = Document()

    # Márgenes (A4 por defecto; ajustamos márgenes)
    section = doc.sections[0]
    section.top_margin    = Inches(0.6)
    section.bottom_margin = Inches(0.5)
    section.left_margin   = Inches(0.6)
    section.right_margin  = Inches(0.6)

    # Fuente base
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(11)
    style.font.color.rgb = _px(TEXT_COLOR)

    # Header visual (tabla 1x1 sombreada)
    hdr_tbl = doc.add_table(rows=1, cols=1)
    hdr_tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
    hdr_cell = hdr_tbl.cell(0, 0)
    _cell_shade(hdr_cell, BRAND_COLOR)
    p = hdr_cell.paragraphs[0]
    run = p.add_run(BRAND_NAME)
    run.bold = True
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(255, 255, 255)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # Subtítulo
    sub = doc.add_paragraph()
    sub_run = sub.add_run(f"Listado de pasajeros pagantes · Fecha: {date_value:%Y-%m-%d} · Bus: {bus_code_clean}")
    sub_run.font.size = Pt(9)
    sub_run.font.color.rgb = _px(MUTED_COLOR)

    doc.add_paragraph()  # espaciado

    # Tabla de datos
    headers = ["#", "Pasajero", "Doc", "Asiento", "Origen", "Destino", "Precio (Bs)", "Pago"]
    tbl = doc.add_table(rows=1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"

    # Encabezados
    for j, h in enumerate(headers):
        c = tbl.rows[0].cells[j]
        _cell_shade(c, "F7F7F7")
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j != 6 else WD_ALIGN_PARAGRAPH.RIGHT
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(10)

    # Filas
    for idx, r in enumerate(rows, start=1):
        row = tbl.add_row()
        cells = row.cells

        cells[0].text = str(idx)
        cells[1].text = r["pasajeros"]
        cells[2].text = r["doc"]
        cells[3].text = str(r["seat"])
        cells[4].text = r["origin"]
        cells[5].text = r["destination"]
        cells[6].text = r["price"]
        cells[7].text = r["paid_at"]

        # alineaciones
        cells[6].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for c in cells:
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for p in c.paragraphs:
                p.runs[0].font.size = Pt(10)

    # Fila de totales (como una pequeña tabla al final)
    doc.add_paragraph()  # espaciado
    totals_tbl = doc.add_table(rows=1, cols=2)
    totals_tbl.alignment = WD_TABLE_ALIGNMENT.RIGHT
    c1, c2 = totals_tbl.rows[0].cells
    c1.text = "Total Bs."
    c2.text = f"{Decimal(total_amount or 0):.2f}"
    c1.paragraphs[0].runs[0].bold = True
    c2.paragraphs[0].runs[0].bold = True
    c2.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT

    # Total pasajeros
    p = doc.add_paragraph(f"Total pasajeros: {len(rows)}")
    p.runs[0].font.size = Pt(10)

    # Footer
    foot = doc.add_paragraph()
    run = foot.add_run(f"Generado automáticamente por el sistema. {BRAND_NAME}.")
    run.font.size = Pt(9)
    run.font.color.rgb = _px(MUTED_COLOR)

    # Guardar a bytes
    out = io.BytesIO()
    doc.save(out)
    data = out.getvalue()

    print(f"[DEBUG] Bytes DOCX generados: {len(data)}")
    # Los .docx comienzan con 'PK' (zip)
    print(f"[DEBUG] Encabezado: {data[:2]!r}")  # b'PK'
    if not data.startswith(b"PK"):
        raise RuntimeError("El renderer no devolvió un DOCX válido.")

    return data
