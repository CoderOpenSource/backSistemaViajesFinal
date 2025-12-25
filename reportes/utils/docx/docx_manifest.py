# apps/reportes/utils/docx/docx_manifest.py
from __future__ import annotations

import io
from typing import Iterable, Dict, Any, List, Optional

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.shared import OxmlElement, qn

# ===================== Branding & colores =====================
BRAND_NAME   = "Serranos del Oriente"
BRAND_COLOR  = "0a5c0a"  # hex sin '#'
TEXT_COLOR   = "111111"
MUTED_COLOR  = "666666"
BORDER_GRAY  = "DDDDDD"

# ===================== Helpers de estilo =====================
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

def _norm(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "pasajeros":     r.get("pasajeros") or "",
            "doc":           r.get("doc") or "—",
            "seat":          r.get("seat") or "—",
            "presented_at":  r.get("presented_at") or "—",
            "visa_check":    r.get("visa_check") or "—",
            "origin":        r.get("origin") or "",
            "destination":   r.get("destination") or "",
        })
    return out

def _cell(cell, text, *, bold=False, center=False, size=10):
    p = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run("" if text is None else str(text))
    run.bold = bold
    run.font.size = Pt(size)

# ===================== Builder =====================
def build_boarding_manifest_docx_bytes(
    *,
    rows_from_service: Iterable[Dict[str, Any]],
    date_str: Optional[str] = None,
    route_name: Optional[str] = None,
    bus_code: Optional[str] = None,
    departure_dt_str: Optional[str] = None,
) -> bytes:
    """
    Genera el Manifiesto de embarque (visado) con los mismos estilos/diseño
    que el reporte de 'pasajeros pagantes'.
    """
    rows = _norm(rows_from_service)

    # Derivar título de ruta si no viene
    route_title = route_name
    if not route_title and rows:
        o = rows[0].get("origin") or ""
        d = rows[0].get("destination") or ""
        if o or d:
            route_title = f"{o} → {d}"

    # Documento base
    doc = Document()

    # Márgenes (A4 por defecto)
    section = doc.sections[0]
    section.top_margin    = Inches(0.6)
    section.bottom_margin = Inches(0.5)
    section.left_margin   = Inches(0.6)
    section.right_margin  = Inches(0.6)

    # Fuente base (Arial 11, color texto)
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(11)
    style.font.color.rgb = _px(TEXT_COLOR)

    # ===== Header visual (banda con color de marca) =====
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

    # Subtítulo (muted)
    sub = doc.add_paragraph()
    sub_run = sub.add_run("Manifiesto de embarque (visado) — antes de partir")
    sub_run.font.size = Pt(9)
    sub_run.font.color.rgb = _px(MUTED_COLOR)

    # Ruta (si aplica)
    if route_title:
        rt = doc.add_paragraph()
        rt_run = rt.add_run(route_title)
        rt_run.bold = True
        rt_run.font.size = Pt(12)

    # Meta (Fecha, Bus, Salida)
    meta_parts = []
    if date_str:          meta_parts.append(f"Fecha: {date_str}")
    if bus_code:          meta_parts.append(f"Bus: {bus_code}")
    if departure_dt_str:  meta_parts.append(f"Salida: {departure_dt_str}")
    if meta_parts:
        meta = doc.add_paragraph("   •   ".join(meta_parts))
        meta.runs[0].font.size = Pt(10)

    # Espaciado
    doc.add_paragraph()

    # ===== Tabla de datos =====
    cols = ["#", "Pasajero", "Doc", "Asiento", "Check-in", "Visa"]
    table = doc.add_table(rows=1, cols=len(cols))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"

    # Encabezados (fondo gris claro, tamaño 10)
    for j, h in enumerate(cols):
        c = table.rows[0].cells[j]
        _cell_shade(c, "F7F7F7")
        p = c.paragraphs[0]
        # Alinear centro en columnas numéricas / de control
        center = j in (0, 3, 4, 5)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(10)

    # Filas
    for idx, r in enumerate(rows, start=1):
        row = table.add_row()
        cells = row.cells

        data = [
            str(idx),
            r["pasajeros"],
            r["doc"],
            str(r["seat"]),
            r["presented_at"],
            r["visa_check"],
        ]

        for j, v in enumerate(data):
            cells[j].text = ""  # limpiar para usar nuestro tamaño uniforme
            _cell(cells[j], v, center=(j in (0, 3, 4, 5)), size=10)
            cells[j].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    # Espaciado y footer (muted)
    doc.add_paragraph()
    foot = doc.add_paragraph()
    frun = foot.add_run(f"Generado automáticamente por el sistema. {BRAND_NAME}.")
    frun.font.size = Pt(9)
    frun.font.color.rgb = _px(MUTED_COLOR)

    # A bytes
    buf = io.BytesIO()
    doc.save(buf)
    data = buf.getvalue()

    # (opcional) pequeña verificación zip/DOCX
    if not data.startswith(b"PK"):
        raise RuntimeError("El renderer no devolvió un DOCX válido.")

    return data
