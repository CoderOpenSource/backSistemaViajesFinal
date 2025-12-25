# apps/reportes/utils/docx/docx_present_not_boarded.py
from __future__ import annotations

import io
from typing import Iterable, Dict, Any, List, Optional

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.shared import OxmlElement, qn

# ===================== Branding & colores (alineado con pagantes) =====================
BRAND_NAME   = "Serranos del Oriente"
BRAND_COLOR  = "0a5c0a"  # hex sin '#'
TEXT_COLOR   = "111111"
MUTED_COLOR  = "666666"
BORDER_GRAY  = "DDDDDD"

# ---------- helpers de estilo ----------
def _px(docx_color_hex: str) -> RGBColor:
    """ '#RRGGBB' o 'RRGGBB' -> RGBColor """
    h = docx_color_hex[1:] if docx_color_hex.startswith("#") else docx_color_hex
    return RGBColor.from_string(h.upper())

def _cell_shade(cell, hex_color: str):
    """Fondo de celda (DOCX shading)."""
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color.upper())
    tcPr.append(shd)

def _cell(cell, text, *, bold=False, center=False, size=10):
    p = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run("" if text is None else str(text))
    run.bold = bold
    run.font.size = Pt(size)

# ---------- normalización ----------
def _norm(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "pasajeros":    r.get("pasajeros") or "",
            "doc":          r.get("doc") or "—",
            "seat":         r.get("seat") or "—",
            "origin":       r.get("origin") or "—",
            "destination":  r.get("destination") or "—",
            "presented_at": r.get("presented_at") or "—",
            "boarded_at":   r.get("boarded_at") or "—",
        })
    return out

# ---------- builder ----------
def build_present_not_boarded_docx_bytes(
    *,
    date_str: str,
    bus_code: Optional[str],
    rows_from_service: Iterable[Dict[str, Any]],
) -> bytes:
    rows = _norm(rows_from_service)
    total = len(rows)

    # Documento base
    doc = Document()

    # Márgenes (A4 por defecto; igual que 'pagantes')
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
    sub_run = sub.add_run("Presentes que NO abordaron")
    sub_run.font.size = Pt(9)
    sub_run.font.color.rgb = _px(MUTED_COLOR)

    # Meta (Fecha, Bus)
    meta = doc.add_paragraph(f"Fecha: {date_str}   •   Bus: {bus_code or 'Todos'}")
    meta.runs[0].font.size = Pt(10)

    # Espaciado
    doc.add_paragraph()

    # ===== Tabla =====
    cols = ["#", "Pasajero", "Doc", "Asiento", "Origen", "Destino", "Check-in", "Abordó"]
    table = doc.add_table(rows=1, cols=len(cols))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"

    # Encabezados (gris claro, tamaño 10)
    hdr = table.rows[0].cells
    for i, c in enumerate(cols):
        _cell_shade(hdr[i], "F7F7F7")
        center_hdr = i in (0, 3, 6, 7)
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center_hdr else WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(c)
        r.bold = True
        r.font.size = Pt(10)

    # Filas
    for idx, r in enumerate(rows, start=1):
        cs = table.add_row().cells
        data = [
            idx,
            r["pasajeros"],
            r["doc"],
            r["seat"],
            r["origin"],
            r["destination"],
            r["presented_at"],
            r["boarded_at"],
        ]
        for j, v in enumerate(data):
            cs[j].text = ""  # limpiamos para tamaño uniforme
            _cell(cs[j], v, center=(j in (0, 3, 6, 7)), size=10)
            cs[j].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    # Espaciado
    doc.add_paragraph()

    # Totales
    tot = doc.add_paragraph(f"Total pasajeros: {total}")
    tot.runs[0].bold = True
    tot.runs[0].font.size = Pt(10)

    # Footer (muted)
    foot = doc.add_paragraph()
    frun = foot.add_run(f"Generado automáticamente por el sistema. {BRAND_NAME}.")
    frun.font.size = Pt(9)
    frun.font.color.rgb = _px(MUTED_COLOR)

    # Guardar a bytes
    buf = io.BytesIO()
    doc.save(buf)
    data = buf.getvalue()

    # Verificación opcional
    if not data.startswith(b"PK"):
        raise RuntimeError("El renderer no devolvió un DOCX válido.")

    return data
