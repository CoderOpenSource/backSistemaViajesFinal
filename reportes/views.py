# apps/reportes/views.py
from __future__ import annotations

from datetime import datetime
from django.http import Http404, HttpResponse
from django.utils.encoding import smart_str
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response

# ====== REPORT BUILDERS (PDF/XLSX/DOCX) ======
from reportes.utils.pdf.pdf import build_paid_passengers_pdf_bytes
from reportes.utils.xlsx.xlsx import build_paid_passengers_xlsx_bytes
from .utils.docx.docx import build_paid_passengers_docx_bytes

from reportes.utils.pdf.pdf_minors import build_minors_pdf_bytes
from reportes.utils.xlsx.xlsx_minors import build_minors_xlsx_bytes
from .utils.docx.docx_minors import build_minors_docx_bytes

from .utils.pdf.pdf_present_not_boarded import build_present_not_boarded_pdf_bytes
from .utils.xlsx.xlsx_present_not_boarded import build_present_not_boarded_xlsx_bytes
from .utils.docx.docx_present_not_boarded import (
    build_present_not_boarded_docx_bytes,
)

from .utils.pdf.pdf_manifest import build_boarding_manifest_pdf_bytes
from .utils.xlsx.xlsx_manifest import build_boarding_manifest_xlsx_bytes
from .utils.docx.docx_manifest import build_boarding_manifest_docx_bytes

# ====== SERVICES (queries a DB / rows builders) ======
from .services import (
    rpt_minor_tickets,
    build_minor_rows_with_permanent_guardian,
    rpt_present_not_boarded_attendances,
    build_present_not_boarded_rows,
    rpt_boarding_manifest_by_departure,
    build_boarding_manifest_rows, rpt_paid_passenger_tickets, build_paid_passenger_rows,
)


PDF_CT = "application/pdf"
DOCX_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ReportsViewSet(viewsets.ViewSet):
    """
    Endpoints esperados por el front (sin /api en el TS):
      - /reportes/paid-passengers-pdf/?date=YYYY-MM-DD&bus=BUS-CODE[&dl=1]
      - /reportes/paid-passengers-xlsx/?date=YYYY-MM-DD&bus=BUS-CODE
      - /reportes/paid-passengers-docx/?date=YYYY-MM-DD&bus=BUS-CODE[&dl=1]

      - /reportes/minors-pdf/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]
      - /reportes/minors-xlsx/?date=YYYY-MM-DD[&bus=BUS-CODE]
      - /reportes/minors-docx/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]

      - /reportes/present-not-boarded-pdf/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]
      - /reportes/present-not-boarded-xlsx/?date=YYYY-MM-DD[&bus=BUS-CODE]
      - /reportes/present-not-boarded-docx/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]

      - /reportes/boarding-manifest-pdf/?departure_id=ID[&dl=1]
      - /reportes/boarding-manifest-xlsx/?departure_id=ID
      - /reportes/boarding-manifest-docx/?departure_id=ID[&dl=1]
    """
    permission_classes = [permissions.IsAuthenticated]

    # =======================
    # 1) PAGANTES
    # =======================
    @action(detail=False, methods=["get"], url_path="paid-passengers-pdf")
    def paid_passengers_pdf(self, request):
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")
        if not date_s or not bus_code:
            raise Http404("Parámetros requeridos: ?date=YYYY-MM-DD&bus=BUS-CODE")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        pdf_bytes = build_paid_passengers_pdf_bytes(date_value=d, bus_code=bus_code)

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        filename = f"pasajeros_pagantes_{date_s}_{bus_code}.pdf"

        resp = HttpResponse(pdf_bytes, content_type=PDF_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(pdf_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="paid-passengers-xlsx")
    def paid_passengers_xlsx(self, request):
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")
        if not date_s or not bus_code:
            raise Http404("Parámetros requeridos: ?date=YYYY-MM-DD&bus=BUS-CODE")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        xlsx_bytes = build_paid_passengers_xlsx_bytes(date_value=d, bus_code=bus_code)

        filename = f"pasajeros_pagantes_{date_s}_{bus_code}.xlsx"
        resp = HttpResponse(xlsx_bytes, content_type=XLSX_CT)
        resp["Content-Disposition"] = f'attachment; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(xlsx_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="paid-passengers-docx")
    def paid_passengers_docx(self, request):
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")
        if not date_s or not bus_code:
            raise Http404("Parámetros requeridos: ?date=YYYY-MM-DD&bus=BUS-CODE")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        docx_bytes = build_paid_passengers_docx_bytes(date_value=d, bus_code=bus_code)

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        filename = f"pasajeros_pagantes_{date_s}_{bus_code}.docx"

        resp = HttpResponse(docx_bytes, content_type=DOCX_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(docx_bytes))
        return resp

    # =======================
    # 2) MENORES
    # =======================
    @action(detail=False, methods=["get"], url_path="minors-pdf")
    def minors_pdf(self, request):
        """
        /reportes/minors-pdf/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional
        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_minor_tickets(d, bus_code=bus_code, only_paid=True)
        rows = build_minor_rows_with_permanent_guardian(qs)

        pdf_bytes = build_minors_pdf_bytes(
            date_str=date_s,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        bus_sfx = (bus_code or "ALL")
        filename = f"menores_{date_s}_{bus_sfx}.pdf"

        resp = HttpResponse(pdf_bytes, content_type=PDF_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(pdf_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="minors-xlsx")
    def minors_xlsx(self, request):
        """
        /reportes/minors-xlsx/?date=YYYY-MM-DD[&bus=BUS-CODE]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional
        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_minor_tickets(d, bus_code=bus_code, only_paid=True)
        rows = build_minor_rows_with_permanent_guardian(qs)

        xlsx_bytes = build_minors_xlsx_bytes(
            date_str=date_s,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        bus_sfx = (bus_code or "ALL")
        filename = f"menores_{date_s}_{bus_sfx}.xlsx"

        resp = HttpResponse(xlsx_bytes, content_type=XLSX_CT)
        resp["Content-Disposition"] = f'attachment; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(xlsx_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="minors-docx")
    def minors_docx(self, request):
        """
        /reportes/minors-docx/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional
        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_minor_tickets(d, bus_code=bus_code, only_paid=True)
        rows = build_minor_rows_with_permanent_guardian(qs)

        docx_bytes = build_minors_docx_bytes(
            date_str=date_s,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        bus_sfx = (bus_code or "ALL")
        filename = f"menores_{date_s}_{bus_sfx}.docx"

        resp = HttpResponse(docx_bytes, content_type=DOCX_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(docx_bytes))
        return resp

    # =======================
    # 3) PRESENTES QUE NO ABORDARON
    # =======================
    @action(detail=False, methods=["get"], url_path="present-not-boarded-pdf")
    def present_not_boarded_pdf(self, request):
        """
        /reportes/present-not-boarded-pdf/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional
        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_present_not_boarded_attendances(d, bus_code=bus_code)
        rows = build_present_not_boarded_rows(qs)

        pdf_bytes = build_present_not_boarded_pdf_bytes(
            date_str=date_s,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        bus_sfx = (bus_code or "ALL")
        filename = f"presentes_sin_embarcar_{date_s}_{bus_sfx}.pdf"

        resp = HttpResponse(pdf_bytes, content_type=PDF_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(pdf_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="present-not-boarded-xlsx")
    def present_not_boarded_xlsx(self, request):
        """
        /reportes/present-not-boarded-xlsx/?date=YYYY-MM-DD[&bus=BUS-CODE]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional
        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_present_not_boarded_attendances(d, bus_code=bus_code)
        rows = build_present_not_boarded_rows(qs)

        xlsx_bytes = build_present_not_boarded_xlsx_bytes(
            date_str=date_s,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        bus_sfx = (bus_code or "ALL")
        filename = f"presentes_sin_embarcar_{date_s}_{bus_sfx}.xlsx"

        resp = HttpResponse(xlsx_bytes, content_type=XLSX_CT)
        resp["Content-Disposition"] = f'attachment; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(xlsx_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="present-not-boarded-docx")
    def present_not_boarded_docx(self, request):
        """
        /reportes/present-not-boarded-docx/?date=YYYY-MM-DD[&bus=BUS-CODE][&dl=1]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional
        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_present_not_boarded_attendances(d, bus_code=bus_code)
        rows = build_present_not_boarded_rows(qs)

        docx_bytes = build_present_not_boarded_docx_bytes(
            date_str=date_s,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        bus_sfx = (bus_code or "ALL")
        filename = f"presentes_sin_embarcar_{date_s}_{bus_sfx}.docx"

        resp = HttpResponse(docx_bytes, content_type=DOCX_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(docx_bytes))
        return resp

    # =======================
    # 4) MANIFIESTO POR SALIDA (lo que usa el front)
    # =======================
    @action(detail=False, methods=["get"], url_path="boarding-manifest-pdf")
    def boarding_manifest_pdf(self, request):
        """
        /reportes/boarding-manifest-pdf/?departure_id=ID[&dl=1]
        """
        dep_id = request.query_params.get("departure_id")
        if not dep_id:
            raise Http404("Parámetro requerido: ?departure_id=ID")

        qs = rpt_boarding_manifest_by_departure(dep_id)
        rows = build_boarding_manifest_rows(qs)

        # Etiquetas opcionales (si tu builder no las calcula solo)
        date_str = ""
        bus_code = ""
        if rows:
            date_str = str(rows[0].get("departure_datetime") or "")[:16]
            bus_code = rows[0].get("bus") or ""

        pdf_bytes = build_boarding_manifest_pdf_bytes(
            date_str=date_str,
            bus_code=bus_code,
            rows_from_service=rows,
        )

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        filename = f"manifiesto_departure_{dep_id}.pdf"

        resp = HttpResponse(pdf_bytes, content_type=PDF_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(pdf_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="boarding-manifest-xlsx")
    def boarding_manifest_xlsx(self, request):
        """
        /reportes/boarding-manifest-xlsx/?departure_id=ID
        """
        dep_id = request.query_params.get("departure_id")
        if not dep_id:
            raise Http404("Parámetro requerido: ?departure_id=ID")

        qs = rpt_boarding_manifest_by_departure(dep_id)
        rows = build_boarding_manifest_rows(qs)

        # Etiquetas opcionales para el header de Excel
        date_str = ""
        bus_code = ""
        label = f"Manifiesto · Salida {dep_id}"
        if rows:
            date_str = str(rows[0].get("departure_datetime") or "")[:16]
            bus_code = rows[0].get("bus") or ""
            if date_str or bus_code:
                label = f"Manifiesto · Fecha/Hora: {date_str or '—'}" + (
                    f" · Bus: {bus_code}" if bus_code else ""
                )

        xlsx_bytes = build_boarding_manifest_xlsx_bytes(
            rows_from_service=rows,
            date_str=date_str,
            bus_code=bus_code,
            departure_label=label,
        )
        filename = f"manifiesto_departure_{dep_id}.xlsx"

        resp = HttpResponse(xlsx_bytes, content_type=XLSX_CT)
        resp["Content-Disposition"] = f'attachment; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(xlsx_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="boarding-manifest-docx")
    def boarding_manifest_docx(self, request):
        """
        /reportes/boarding-manifest-docx/?departure_id=ID[&dl=1]
        """
        dep_id = request.query_params.get("departure_id")
        if not dep_id:
            raise Http404("Parámetro requerido: ?departure_id=ID")

        qs = rpt_boarding_manifest_by_departure(dep_id)
        rows = build_boarding_manifest_rows(qs)

        # Etiquetas opcionales para el header
        date_str = ""
        bus_code = ""
        if rows:
            date_str = str(rows[0].get("departure_datetime") or "")[:16]
            bus_code = rows[0].get("bus") or ""

        docx_bytes = build_boarding_manifest_docx_bytes(
            rows_from_service=rows,
            date_str=date_str,
            bus_code=bus_code,
        )

        disp = "attachment" if request.query_params.get("dl") == "1" else "inline"
        filename = f"manifiesto_departure_{dep_id}.docx"

        resp = HttpResponse(docx_bytes, content_type=DOCX_CT)
        resp["Content-Disposition"] = f'{disp}; filename="{smart_str(filename)}"'
        resp["Content-Length"] = str(len(docx_bytes))
        return resp

    @action(detail=False, methods=["get"], url_path="paid-passengers-json")
    def paid_passengers_json(self, request):
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")
        if not date_s or not bus_code:
            raise Http404("Parámetros requeridos: ?date=YYYY-MM-DD&bus=BUS-CODE")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_paid_passenger_tickets(d, bus_code=bus_code)
        rows = build_paid_passenger_rows(qs)

        return Response({
            "type": "paid-passengers",
            "date": date_s,
            "bus": bus_code,
            "total": len(rows),
            "rows": rows,
        })

    @action(detail=False, methods=["get"], url_path="minors-json")
    def minors_json(self, request):
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")

        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida")

        qs = rpt_minor_tickets(d, bus_code=bus_code, only_paid=True)
        rows = build_minor_rows_with_permanent_guardian(qs)

        return Response({
            "type": "minors",
            "date": date_s,
            "bus": bus_code or "ALL",
            "total": len(rows),
            "rows": rows,
        })
    @action(detail=False, methods=["get"], url_path="present-not-boarded-json")
    def present_not_boarded_json(self, request):
        """
        /reportes/present-not-boarded-json/?date=YYYY-MM-DD[&bus=BUS-CODE]
        """
        date_s = request.query_params.get("date")
        bus_code = request.query_params.get("bus")  # opcional

        if not date_s:
            raise Http404("Parámetro requerido: ?date=YYYY-MM-DD")

        try:
            d = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            raise Http404("Fecha inválida. Formato: YYYY-MM-DD")

        qs = rpt_present_not_boarded_attendances(d, bus_code=bus_code)
        rows = build_present_not_boarded_rows(qs)

        return Response({
            "type": "present-not-boarded",
            "date": date_s,
            "bus": bus_code or "ALL",
            "total": len(rows),
            "rows": rows,
        })


    @action(detail=False, methods=["get"], url_path="boarding-manifest-json")
    def boarding_manifest_json(self, request):
        dep_id = request.query_params.get("departure_id")
        if not dep_id:
            raise Http404("Parámetro requerido: ?departure_id=ID")

        qs = rpt_boarding_manifest_by_departure(dep_id)
        rows = build_boarding_manifest_rows(qs)

        return Response({
            "type": "boarding-manifest",
            "departure_id": dep_id,
            "total": len(rows),
            "rows": rows,
        })
