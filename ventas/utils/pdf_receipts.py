# utils/pdf_receipts.py
import io
import base64
from decimal import Decimal
from typing import Dict, Any, List

from django.template import engines
from django.utils import timezone

from xhtml2pdf import pisa  # 👈 sin DLLs ni binarios externos
import qrcode

from cloudinary.uploader import upload as cl_upload

from ventas.models import Receipt  # ajusta si tu app no se llama "ventas"

# ====== CONFIG BÁSICA ======
BRAND_NAME = "Serranos del Oriente"
BRAND_COLOR = "#0a5c0a"   # verde corporativo
TEXT_COLOR = "#111111"
MUTED_COLOR = "#666666"
BORDER_COLOR = "#dddddd"
CURRENCY_FALLBACK = "Bs."   # por defecto en Bolivia


# ========== HELPERS ==========
def _data_uri_qr(text: str) -> str:
    """Genera un QR en data URI PNG para incrustar en HTML."""
    qr = qrcode.QRCode(version=1, box_size=4, border=0)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _format_money(x: Decimal | float | int) -> str:
    return f"{Decimal(x):.2f}"


def _html_to_pdf_bytes(html: str) -> bytes:
    """
    Convierte HTML a PDF con xhtml2pdf y retorna bytes.
    Lanza RuntimeError si hay errores de render.
    """
    src = io.StringIO(html)
    dst = io.BytesIO()
    result = pisa.CreatePDF(src, dest=dst, encoding="utf-8")
    if result.err:
        raise RuntimeError("Error generando PDF con xhtml2pdf")
    return dst.getvalue()


def _render_html(context: Dict[str, Any]) -> str:
    """
    Render con Django Template en memoria.
    NOTA: xhtml2pdf soporta CSS básico; evitamos flex/grid/gradients/position fixed.
    Usamos tablas para layout.
    """
    template_str = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Recibo {{ rec.number }}</title>
  <style>
    @page { size: A4; margin: 16mm; }
    body { font-family: Helvetica, Arial, sans-serif; color: {{ TEXT_COLOR }}; font-size: 11pt; }
    .wrap { width: 100%; }
    .header { background-color: {{ BRAND_COLOR }}; color: #ffffff; padding: 10pt; }
    .h-title { font-size: 14pt; margin: 0; padding: 0; }
    .small { font-size: 9pt; color: #f0f0f0; }
    .section-title { font-size: 12pt; color: {{ BRAND_COLOR }}; margin: 10pt 0 4pt; }
    .box { border: 1pt solid {{ BORDER_COLOR }}; padding: 8pt; }
    table { width: 100%; border-collapse: collapse; }
    .kv td { padding: 2pt 0; font-size: 10pt; }
    .kv .k { color: {{ MUTED_COLOR }}; width: 24%; }
    .kv .v { width: 76%; }
    .tickets th, .tickets td { border-bottom: 1pt solid {{ BORDER_COLOR }}; padding: 6pt 2pt; font-size: 10pt; }
    .tickets th { background-color: #f7f7f7; }
    .right { text-align: right; }
    .total-row td { padding-top: 8pt; font-weight: bold; border-top: 1pt solid {{ BORDER_COLOR }}; }
    .footer { margin-top: 10pt; font-size: 9pt; color: {{ MUTED_COLOR }}; }
    .row { width: 100%; }
    .col { width: 49%; vertical-align: top; }
    .spacer { height: 6pt; }
    img.qr { width: 72pt; height: 72pt; }
  </style>
</head>
<body>
  <div class="wrap">
    <table width="100%" cellspacing="0" cellpadding="0">
      <tr>
        <td class="header">
          <div class="h-title">{{ BRAND_NAME }}</div>
          <div class="small">
            Recibo Nº {{ rec.number }}
            &nbsp;&nbsp;|&nbsp;&nbsp; Emitido: {{ issued_at }}
            &nbsp;&nbsp;|&nbsp;&nbsp; {{ currency }}
          </div>
        </td>
        <td class="header" style="text-align:right; width:90pt;">
          <img class="qr" src="{{ qr_uri }}" />
        </td>
      </tr>
    </table>

    <div class="spacer"></div>

    <table class="row" cellspacing="0" cellpadding="0">
      <tr>
        <td class="col">
          <div class="section-title">Oficina</div>
          <div class="box">
            <table class="kv">
              <tr><td class="k">Código</td><td class="v"><b>{{ office.code }}</b></td></tr>
              <tr><td class="k">Nombre</td><td class="v">{{ office.name }}</td></tr>
              <tr><td class="k">Cajero</td><td class="v">{{ issuer }}</td></tr>
            </table>
          </div>
        </td>
        <td style="width:2%"></td>
        <td class="col">
          <div class="section-title">Orden</div>
          <div class="box">
            <table class="kv">
              <tr><td class="k">ID</td><td class="v">{{ order.id }}</td></tr>
              <tr><td class="k">Comprador</td><td class="v">{{ order.buyer_name }}</td></tr>
              <tr><td class="k">Documento</td><td class="v">{{ order.buyer_doc }}</td></tr>
            </table>
          </div>
        </td>
      </tr>
    </table>

    <div class="spacer"></div>

    <table class="row" cellspacing="0" cellpadding="0">
      <tr>
        <td class="col">
          <div class="section-title">Ruta</div>
          <div class="box">
            <table class="kv">
              <tr><td class="k">Tramo</td><td class="v">{{ route.origin }} → {{ route.destination }}</td></tr>
              <tr><td class="k">Salida</td><td class="v">{{ route.departure_dt }}</td></tr>
            </table>
          </div>
        </td>
        <td style="width:2%"></td>
        <td class="col">
          <div class="section-title">Pago</div>
          <div class="box">
            <table class="kv">
              <tr><td class="k">Método</td><td class="v">{{ payment.method }}</td></tr>
              <tr><td class="k">Transacción</td><td class="v">{{ payment.txid }}</td></tr>
              <tr><td class="k">Pagado</td><td class="v">{{ payment.paid_at }}</td></tr>
            </table>
          </div>
        </td>
      </tr>
    </table>

    <div class="section-title">Boletos</div>
    <table class="tickets">
      <thead>
        <tr>
          <th>Asiento</th>
          <th>Pasajero</th>
          <th>Doc</th>
          <th class="right">Precio</th>
        </tr>
      </thead>
      <tbody>
        {% for t in tickets %}
        <tr>
          <td>{{ t.seat }}</td>
          <td>{{ t.pasajeros }}</td>
          <td>{{ t.doc }}</td>
          <td class="right">{{ currency }} {{ t.price }}</td>
        </tr>
        {% endfor %}
      </tbody>
      <tfoot>
        <tr class="total-row">
          <td colspan="3" class="right">Total</td>
          <td class="right">{{ currency }} {{ total }}</td>
        </tr>
      </tfoot>
    </table>

    <div class="footer">
      Comprobante generado automáticamente por el sistema de ventas. {{ BRAND_NAME }}.
      Conserva este documento para control. Presenta el QR para validación.
    </div>
  </div>
</body>
</html>
    """
    django_engine = engines["django"]
    tpl = django_engine.from_string(template_str)
    return tpl.render(context)


# ========== FUNCIÓN PRINCIPAL ==========
def generate_receipt_pdf(receipt: Receipt) -> Receipt:
    """
    Renderiza y sube el PDF del recibo a Cloudinary (resource_type=raw),
    guardando la URL segura en receipt.receipt_pdf. Retorna el recibo actualizado.
    """
    pay = receipt.payment
    order = pay.order

    # Tickets de la orden (ajusta filtro si quieres solo pagados)
    tickets_qs = (
        order.tickets.select_related("pasajeros", "seat", "origin", "destination")
        .order_by("seat_id")
    )

    issued_at = timezone.localtime(receipt.issued_at).strftime("%Y-%m-%d %H:%M")
    departure_dt = (
        timezone.localtime(getattr(order.departure, "departure_time"))
        .strftime("%Y-%m-%d %H:%M")
        if hasattr(order.departure, "departure_time") and getattr(order.departure, "departure_time")
        else "—"
    )
    paid_at = timezone.localtime(pay.paid_at).strftime("%Y-%m-%d %H:%M") if pay.paid_at else "—"

    # Items de tabla
    tickets_ctx: List[Dict[str, Any]] = []
    total = Decimal("0.00")
    for t in tickets_qs:
        price = t.price or Decimal("0.00")
        total += price
        tickets_ctx.append({
            "seat": getattr(t.seat, "number", t.seat_id),
            "pasajeros": str(t.passenger),
            "doc": getattr(t.passenger, "document", "") or "",
            "price": _format_money(price),
        })

    currency_label = getattr(receipt, "currency", None) or getattr(pay, "currency", None) or CURRENCY_FALLBACK

    context: Dict[str, Any] = {
        "rec": {"number": receipt.number},
        "issued_at": issued_at,
        "office": {
            "code": getattr(receipt.issuer_office, "code", "—"),
            "name": getattr(receipt.issuer_office, "name", "—"),
        },
        "issuer": str(receipt.issuer) if receipt.issuer_id else "—",
        "order": {
            "id": str(order.id),
            "buyer_name": order.buyer_name or "",
            "buyer_doc": order.buyer_doc or "",
        },
        "route": {
    "origin": getattr(order.origin, "name", "—"),
    "destination": getattr(order.destination, "name", "—"),
    "departure_dt": departure_dt,
},

        "payment": {
            "method": getattr(pay.method, "name", None) or pay.method.code,
            "txid": pay.transaction_id or "—",
            "paid_at": paid_at,
        },
        "tickets": tickets_ctx,
        "total": _format_money(receipt.total_amount or pay.amount),
        "qr_uri": _data_uri_qr(receipt.number),
        "currency": currency_label,
        # branding para el template
        "BRAND_NAME": BRAND_NAME,
        "BRAND_COLOR": BRAND_COLOR,
        "TEXT_COLOR": TEXT_COLOR,
        "MUTED_COLOR": MUTED_COLOR,
        "BORDER_COLOR": BORDER_COLOR,
    }

    html = _render_html(context)
    pdf_bytes = _html_to_pdf_bytes(html)

    # Subir a Cloudinary (como recurso raw)
    public_id = f"receipt_{receipt.number}"
    upload_res = cl_upload(
        io.BytesIO(pdf_bytes),
        folder="ventas/receipts",
        public_id=public_id,
        resource_type="raw",
        overwrite=True,
        filename=f"{public_id}.pdf",
    )

    secure_url = upload_res.get("secure_url")
    receipt.receipt_pdf = secure_url
    receipt.save(update_fields=["receipt_pdf"])

    return receipt
