# apps/reportes/utils/xlsx_manifest.py
from __future__ import annotations

import io
from typing import List, Dict, Any
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

BRAND_NAME = "Serranos del Oriente"

def build_boarding_manifest_xlsx_bytes(
    *,
    rows_from_service: List[Dict[str, Any]],
    date_str: str | None = None,
    bus_code: str | None = None,
    departure_label: str | None = None,
) -> bytes:
    """
    Genera XLSX para 'Manifiesto para visado (antes de partir)' por salida específica.

    rows_from_service: salida de build_boarding_manifest_rows(qs), con llaves:
      - departure_datetime, bus, deck, seat, origin, destination,
        pasajeros, doc, attendance_state, presented_at, boarded_at,
        visa_check, observations

    El encabezado usa (en este orden de preferencia):
      - departure_label (si lo envías)
      - date_str y bus_code
      - si no, toma de la primera fila rows_from_service[0]
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Manifiesto"

    # --------- Estilos ----------
    header_fill = PatternFill("solid", fgColor="F2F2F2")
    thin = Side(style="thin", color="DDDDDD")
    border = Border(top=thin, left=thin, right=thin, bottom=thin)
    header_font = Font(bold=True)
    center = Alignment(horizontal="center")
    wrap = Alignment(wrap_text=True)

    # --------- Encabezado ----------
    # Derivar encabezado si no viene todo
    if not departure_label:
        # intentar con date/bus
        date_part = date_str or ""
        bus_part = (bus_code or "")
        if not (date_part and bus_part) and rows_from_service:
            r0 = rows_from_service[0]
            date_part = date_part or (str(r0.get("departure_datetime") or "")[:16])
            bus_part = bus_part or (r0.get("bus") or "")
        # ejemplo: "Manifiesto · Fecha/Hora: 2025-09-01 22:00 · Bus: BUS-12"
        label_core = f"Fecha/Hora: {date_part or '—'}"
        if bus_part:
            label_core += f" · Bus: {bus_part}"
        departure_label = f"Manifiesto · {label_core}"

    ws["A1"] = BRAND_NAME
    ws["A1"].font = Font(bold=True, size=14, color="0A5C0A")
    ws["A2"] = departure_label or "Manifiesto para visado"

    # --------- Cabeceras de tabla ----------
    headers = [
        "#", "Piso", "Asiento", "Pasajero", "Doc",
        "Origen", "Destino",
        "Asistencia", "Check-in", "Abordó",
        "Visa", "Observaciones",
    ]
    ws.append(headers)
    header_row = 3
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        # centramos algunas columnas
        if col in (1, 2, 3, 8, 9, 10, 11):
            cell.alignment = center

    # Fijar cabecera
    ws.freeze_panes = f"A{header_row+1}"

    # --------- Filas de datos ----------
    row_idx = header_row + 1
    for idx, r in enumerate(rows_from_service, start=1):
        ws.append([
            idx,
            r.get("deck", ""),
            r.get("seat", ""),
            r.get("pasajeros", ""),
            r.get("doc", ""),
            r.get("origin", ""),
            r.get("destination", ""),
            r.get("attendance_state", ""),
            r.get("presented_at", "—"),
            r.get("boarded_at", "—"),
            r.get("visa_check", ""),       # espacio para ✓/firma
            r.get("observations", ""),     # notas a mano
        ])
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.border = border
            # centrado selectivo
            if c in (1, 2, 3, 8, 9, 10, 11):
                cell.alignment = center
            # Observaciones con wrap
            if c == 12:
                cell.alignment = wrap
        row_idx += 1

    # --------- Auto-ancho ----------
    for col_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for r in range(1, row_idx + 1):
            v = ws.cell(row=r, column=col_idx).value
            max_len = max(max_len, len(str(v)) if v is not None else 0)
        # límites suaves: más ancho en pasajero/observaciones
        base = max_len + 2
        if col_idx in (4, 12):
            base += 6
        ws.column_dimensions[col_letter].width = min(base, 50)

    # --------- Setup de impresión ----------
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0  # alto libre

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
