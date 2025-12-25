# apps/reportes/utils/pdf.py
from __future__ import annotations

import io
from datetime import date as date_cls
from decimal import Decimal
from typing import Iterable
from django.utils import timezone
from datetime import datetime, time, timedelta
from ventas.models import Ticket

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side, NamedStyle
from openpyxl.utils import get_column_letter

BRAND_NAME = "Serranos del Oriente"
BRAND_COLOR = "#0a5c0a"
TEXT_COLOR = "#111111"
MUTED_COLOR = "#666666"
BORDER_COLOR = "#dddddd"

def build_paid_passengers_xlsx_bytes(*, date_value: date_cls, bus_code: str) -> bytes:
    """
    Genera bytes XLSX:
      - Tickets status=PAID
      - paid_at en el día local [date_value 00:00:00, date_value+1 00:00:00)
      - departure.bus.code == bus_code
    """
    # --- MISMA LÓGICA DE RANGO Y QUERY QUE PDF ---
    tz = timezone.get_current_timezone()
    start_naive = datetime.combine(date_value, time.min)
    start = timezone.make_aware(start_naive, tz)
    end = start + timedelta(days=1)
    bus_code_clean = (bus_code or "").strip()

    qs: Iterable[Ticket] = (
        Ticket.objects.select_related(
            "pasajeros", "seat", "origin", "destination", "departure", "departure__bus",
        )
        .filter(
            status=Ticket.STATUS_PAID,
            paid_at__gte=start,
            paid_at__lt=end,
            departure__bus__code=bus_code_clean,
        )
        .order_by("departure__scheduled_departure_at", "seat__number")
    )

    # --- Construir workbook ---
    wb = Workbook()
    ws = wb.active
    ws.title = "Pagantes"

    # Estilos básicos
    header_fill = PatternFill("solid", fgColor="F2F2F2")
    thin = Side(style="thin", color="DDDDDD")
    border = Border(top=thin, left=thin, right=thin, bottom=thin)
    header_font = Font(bold=True)
    right = Alignment(horizontal="right")
    center = Alignment(horizontal="center")

    # Encabezado superior (marca/fecha/bus)
    ws["A1"] = BRAND_NAME
    ws["A1"].font = Font(bold=True, size=14, color="0A5C0A")
    ws["A2"] = f"Listado de pasajeros pagantes · Fecha: {date_value:%Y-%m-%d} · Bus: {bus_code_clean}"

    # Cabeceras de tabla
    headers = ["#", "Pasajero", "Doc", "Asiento", "Origen", "Destino", "Precio (Bs.)", "Pago (HH:MM)"]
    ws.append(headers)
    header_row = 3
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        if col in (1, 4, 7, 8):
            cell.alignment = center

    # Filas de datos
    total_amount = Decimal("0.00")
    row_idx = header_row + 1

    for idx, t in enumerate(qs, start=1):
        total_amount += t.price or Decimal("0.00")

        origin_name = getattr(t.origin, "name", None) or getattr(t.origin, "code", "")
        dest_name   = getattr(t.destination, "name", None) or getattr(t.destination, "code", "")

        row = [
            idx,
            f"{t.passenger.nombres} {t.passenger.apellidos or ''}".strip(),
            f"{t.passenger.tipo_doc} {t.passenger.nro_doc}",
            getattr(t.seat, "number", t.seat_id),
            origin_name,
            dest_name,
            float(t.price or 0),                        # número
            t.paid_at.strftime("%H:%M") if t.paid_at else "—",
        ]
        ws.append(row)

        # bordes/alineación por fila
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=c)
            cell.border = border
            if c in (1, 4, 7, 8):
                cell.alignment = center
            if c == 7:
                cell.number_format = "#,##0.00"
        row_idx += 1

    # Fila de totales
    ws.append(["", "", "", "", "", "Total Bs.", float(total_amount), f"Total pasajeros: {qs.count()}"])
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.border = border
        if c in (6, 7, 8):
            cell.font = Font(bold=True)
        if c == 7:
            cell.number_format = "#,##0.00"
            cell.alignment = center

    # Auto ancho de columnas (simple)
    for col_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for r in range(1, row_idx + 1):
            v = ws.cell(row=r, column=col_idx).value
            max_len = max(max_len, len(str(v)) if v is not None else 0)
        ws.column_dimensions[col_letter].width = min(max_len + 2, 40)

    # Bytes
    out = io.BytesIO()
    wb.save(out)
    data = out.getvalue()
    return data
