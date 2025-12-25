# apps/reportes/utils/docx/docx_minors.py
from __future__ import annotations

import io
from typing import Iterable, Dict, Any, List, Optional

from docx import Document
from docx.oxml.shared import OxmlElement, qn
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT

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

def _shade_cell(cell, hex_color: str):
    """Fondo de celda (DOCX shading)."""
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color.upper())
    tcPr.append(shd)

def _set_cell_text(cell, text: str, *, bold=False, align_center=False, size_pt: int = 10):
    p = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if align_center else WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run("" if text is None else str(text))
    run.bold = bold
    run.font.size = Pt(size_pt)

# ---------- normalización de filas ----------
def _normalize_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normaliza las claves esperadas para el DOCX (igual que en PDF).
    Espera dicts con:
      minor_full_name, minor_tipo_doc, minor_doc,
      guardian_full_name, guardian_relation, defensoria_form_number,
      seat, deck, origin, destination, bus, departure_datetime
    """
    out: List[Dict[str, Any]] = []
    for r in rows:
        tipo = (r.get("minor_tipo_doc") or "").strip()
        nro  = (r.get("minor_doc") or "").strip()
        doc  = f"{tipo} {nro}".strip() or "—"

        seat = r.get("seat")
        deck = r.get("deck")
        if seat is None or seat == "":
            seat_s = "—"
        else:
            seat_s = str(seat)
            if deck:
                seat_s += f" ({deck})"

        when = r.get("departure_datetime")
        if getattr(when, "strftime", None):
            when_s = when.strftime("%Y-%m-%d %H:%M")
        else:
            when_s = "—"

        out.append(
            {
                "minor":       r.get("minor_full_name") or "",
                "doc":         doc,
                "guardian":    r.get("guardian_full_name") or "—",
                "relation":    r.get("guardian_relation") or "—",
                "form":        r.get("defensoria_form_number") or "—",
                "seat":        seat_s,
                "origin":      r.get("origin") or "—",
                "destination": r.get("destination") or "—",
                "bus":         r.get("bus") or "—",
                "when":        when_s,
            }
        )
    return out

# ---------- builder ----------
def build_minors_docx_bytes(
    *,
    date_str: str,
    bus_code: Optional[str],
    rows_from_service: Iterable[Dict[str, Any]],
) -> bytes:
    """
    Construye un DOCX con los MISMOS estilos/diseño del reporte de 'pasajeros pagantes'.
    """
    rows = _normalize_rows(rows_from_service)
    total_count = len(rows)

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
    _shade_cell(hdr_cell, BRAND_COLOR)
    p = hdr_cell.paragraphs[0]
    run = p.add_run(BRAND_NAME)
    run.bold = True
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(255, 255, 255)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # Subtítulo (muted)
    sub = doc.add_paragraph()
    sub_run = sub.add_run("Listado de menores viajantes")
    sub_run.font.size = Pt(9)
    sub_run.font.color.rgb = _px(MUTED_COLOR)

    # Meta (Fecha, Bus)
    meta = doc.add_paragraph(f"Fecha: {date_str}   •   Bus: {bus_code or '—'}")
    meta.runs[0].font.size = Pt(10)

    # Espaciado
    doc.add_paragraph()

    # ===== Tabla de datos =====
    cols = [
        "#",
        "Menor",
        "Doc",
        "Responsable",
        "Parentesco",
        "Nº Defensoría",
        "Asiento",
        "Origen",
        "Destino",
    ]
    table = doc.add_table(rows=1, cols=len(cols))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = True

    # Encabezados (fondo gris claro, tamaño 10)
    hdr = table.rows[0].cells
    for i, name in enumerate(cols):
        _shade_cell(hdr[i], "F7F7F7")
        center_hdr = i in (0, 2, 6)
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center_hdr else WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(name)
        r.bold = True
        r.font.size = Pt(10)

    # Cuerpo
    for idx, r in enumerate(rows, start=1):
        row_cells = table.add_row().cells
        data = [
            str(idx),
            r["minor"],
            r["doc"],
            r["guardian"],
            r["relation"],
            r["form"],
            r["seat"],
            r["origin"],
            r["destination"],
        ]
        for i, val in enumerate(data):
            center = i in (0, 2, 6)
            row_cells[i].text = ""  # limpiar para aplicar tamaño uniforme
            _set_cell_text(row_cells[i], str(val), align_center=center, size_pt=10)
            row_cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    # Espaciado
    doc.add_paragraph()

    # Totales (alineado a diseño de 'pagantes')
    tot = doc.add_paragraph(f"Total menores: {total_count}")
    tot.runs[0].bold = True
    tot.runs[0].font.size = Pt(10)

    # Footer (muted)
    foot = doc.add_paragraph()
    frun = foot.add_run(f"Generado automáticamente por el sistema. {BRAND_NAME}.")
    frun.font.size = Pt(9)
    frun.font.color.rgb = _px(MUTED_COLOR)

    # Guardar a bytes
    out = io.BytesIO()
    doc.save(out)
    data = out.getvalue()

    # (opcional) pequeña verificación zip/DOCX
    if not data.startswith(b"PK"):
        raise RuntimeError("El renderer no devolvió un DOCX válido.")

    return data
