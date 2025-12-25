# apps/reportes/utils/xlsx_present_not_boarded.py
from __future__ import annotations

import io
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

BRAND_NAME = "Serranos del Oriente"

def build_present_not_boarded_xlsx_bytes(
    *,
    date_str: str,
    bus_code: str | None,
    rows_from_service: list[dict],
) -> bytes:
    """
    Genera XLSX para 'Presentes que NO abordaron'.
    rows_from_service: dicts con llaves:
      pasajeros, doc, seat, origin, destination, presented_at, boarded_at
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Presentes-sin-embarcar"

    # Estilos
    header_fill = PatternFill("solid", fgColor="F2F2F2")
    thin = Side(style="thin", color="DDDDDD")
    border = Border(top=thin, left=thin, right=thin, bottom=thin)
    header_font = Font(bold=True)
    center = Alignment(horizontal="center")

    # Encabezado
    ws["A1"] = BRAND_NAME
    ws["A1"].font = Font(bold=True, size=14, color="0A5C0A")
    ws["A2"] = f"Presentes que NO abordaron · Fecha: {date_str} · Bus: {bus_code or 'Todos'}"

    headers = ["#", "Pasajero", "Doc", "Asiento", "Origen", "Destino", "Check-in", "Abordó"]
    ws.append(headers)
    header_row = 3
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        if col in (1, 4, 7, 8):
            cell.alignment = center

    # Filas
    row_idx = header_row + 1
    for idx, r in enumerate(rows_from_service, start=1):
        ws.append([
            idx,
            r.get("pasajeros", ""),
            r.get("doc", ""),
            r.get("seat", ""),
            r.get("origin", ""),
            r.get("destination", ""),
            r.get("presented_at", "—"),
            r.get("boarded_at", "—"),
        ])
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.border = border
            if c in (1, 4, 7, 8):
                cell.alignment = center
        row_idx += 1

    # Totales (simple)
    ws.append(["", "", "", "", "", "Total", len(rows_from_service), ""])
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.border = border
        if c in (6, 7):
            cell.font = Font(bold=True)
        if c in (7,):
            cell.alignment = center

    # Auto ancho
    for col_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for r in range(1, row_idx + 1):
            v = ws.cell(row=r, column=col_idx).value
            max_len = max(max_len, len(str(v)) if v is not None else 0)
        ws.column_dimensions[col_letter].width = min(max_len + 2, 40)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
