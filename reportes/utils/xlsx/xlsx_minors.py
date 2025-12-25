# apps/reportes/utils/xlsx_minors.py
from __future__ import annotations

import io
from typing import Iterable, Dict, Any, List
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

BRAND_COLOR = "0a5c0a"  # sin '#'


def _normalize_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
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


def build_minors_xlsx_bytes(
    *,
    date_str: str,
    bus_code: str | None,
    rows_from_service: Iterable[Dict[str, Any]],
) -> bytes:
    """
    Construye un XLSX (bytes) del reporte de menores, a partir de las filas del service.
    """
    rows = _normalize_rows(rows_from_service)

    wb = Workbook()
    ws = wb.active
    ws.title = "Menores"

    # Estilos
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor=BRAND_COLOR)
    thin = Side(style="thin", color="DDDDDD")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")
    right = Alignment(horizontal="right", vertical="center")
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    # Título
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=10)
    cell_title = ws.cell(row=1, column=1, value=f"Listado de menores viajantes • Fecha: {date_str} • Bus: {bus_code or '—'}")
    cell_title.font = Font(bold=True, size=13)
    cell_title.alignment = left

    # Encabezados
    headers = [
        "N°", "Menor", "Doc", "Responsable", "Parentesco",
        "Nº Defensoría", "Piso", "Asiento", "Origen", "Destino",
    ]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=2, column=c)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center
        cell.border = border

    # Filas
    row_idx = 3
    for i, r in enumerate(rows, start=1):
        record = [
            i,
            r["minor"],
            r["doc"],
            r["guardian"],
            r["relation"],
            r["form"],
            r["deck"],
            r["seat"],
            r["origin"],
            r["destination"],
        ]
        ws.append(record)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.alignment = left if c not in (1, 7, 8) else center
            cell.border = border
        row_idx += 1

    # Auto ancho aproximado
    widths = {
        1: 5,   # N°
        2: 28,  # Menor
        3: 18,  # Doc
        4: 28,  # Responsable
        5: 16,  # Parentesco
        6: 16,  # Nº Defensoría
        7: 6,   # Piso
        8: 8,   # Asiento
        9: 14,  # Origen
        10: 14, # Destino
    }
    for col, w in widths.items():
        ws.column_dimensions[chr(64 + col)].width = w

    # Footer de total
    total = len(rows)
    ws.append([])
    ws.append(["", "", "", "", "", "", "", "", "Total menores:", total])
    last_row = ws.max_row
    ws.cell(row=last_row, column=9).font = Font(bold=True)
    ws.cell(row=last_row, column=9).alignment = right
    ws.cell(row=last_row, column=10).font = Font(bold=True)
    ws.cell(row=last_row, column=10).alignment = center

    # Guardar a bytes
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
