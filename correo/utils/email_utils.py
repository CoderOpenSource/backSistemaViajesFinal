# utils/email_utils.py
import requests
from django.conf import settings

def enviar_correo_pago(correo: str, monto: float, metodo: str, fecha: str, nro_boleto: str | None = None, receipt_url: str | None = None) -> dict:
    url = "https://api.brevo.com/v3/smtp/email"
    subject = "Serranos del Oriente - Confirmación de Pago"
    link_html = f'<p>Puedes descargar tu recibo en PDF aquí: <a href="{receipt_url}.pdf">{receipt_url}.pdf</a></p>' if receipt_url else ""
    html = f"""
    <div style="font-family:system-ui,Segoe UI,Arial; color:#333; max-width:600px; margin:auto;">
      <h2 style="margin:0 0 8px; color:#006400;">Serranos del Oriente</h2>
      <p>Estimado cliente,</p>
      <p>Hemos recibido tu pago con los siguientes detalles:</p>
      <ul style="line-height:1.6">
        <li><b>Monto:</b> {monto} Bs.</li>
        <li><b>Método de pago:</b> {metodo}</li>
        <li><b>Fecha:</b> {fecha}</li>
        {"<li><b>Nro de Boleto:</b> " + nro_boleto + "</li>" if nro_boleto else ""}
      </ul>
      {link_html}
      <p style="margin-top:20px;">Gracias por confiar en <b>Serranos del Oriente</b>. ¡Buen viaje! 🚍</p>
      <hr style="margin:20px 0; border:none; border-top:1px solid #ccc;" />
      <p style="font-size:12px; color:#666;">Este correo fue generado automáticamente. Por favor no responder.</p>
    </div>
    """

    payload = {
        "sender": {"name": "Serranos del Oriente", "email": settings.BREVO["SENDER_EMAIL"]},
        "to": [{"email": correo}],
        "subject": subject,
        "htmlContent": html,
    }
    headers = {
        "api-key": settings.BREVO["API_KEY"],
        "accept": "application/json",
        "content-type": "application/json",
    }
    r = requests.post(url, json=payload, headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()
