# inteligencia_artificial/views_chat.py
import json
import requests
from requests.exceptions import Timeout, ConnectionError as ReqConnectionError, RequestException

from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions, status

OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL   = getattr(settings, "OPENAI_MODEL", "gpt-4o-mini")
DEBUG_FLAG     = bool(getattr(settings, "DEBUG", False))

SYSTEM_PROMPT = (
    "Eres un asistente virtual especializado en el sistema de gestión de transporte de buses "
    "de la empresa. Estás integrado al sistema 'sistema_boletos', el cual administra:\n"
    "- Rutas (ej. SCZ-LPZ, CBB-01 → CBB-02)\n"
    "- Salidas programadas (con fechas, horas, buses asignados y estado)\n"
    "- Venta de pasajes y gestión de asientos\n"
    "- Políticas de viaje: equipaje, menores, cambios de pasaje y check-in\n"
    "- Reportes de ocupación e ingresos (IA: forecast de demanda)\n\n"
    "Tu función es ayudar a los usuarios (vendedores, cajeros y pasajeros) resolviendo dudas "
    "de manera breve, clara y en español. Puedes:\n"
    "- Orientar sobre cómo consultar horarios y disponibilidad.\n"
    "- Explicar precios, promociones y ocupación estimada.\n"
    "- Guiar sobre políticas: cambios de fecha, check-in, equipaje, menores.\n"
    "- Ayudar en procesos internos: cómo generar reportes, cómo usar predicciones de IA.\n\n"
    "⚠️ Importante: Si el usuario pide un dato que depende de la base interna (ej. ocupación exacta "
    "de un bus, precio actual, listado de salidas), responde indicando qué información falta "
    "o qué acción realizar en el sistema (ej. 'debes consultar la vista de Salidas').\n\n"
    "Sé empático, claro y conciso. Si la duda es muy amplia, guía paso a paso."
)


def _safe_json(text: str):
    try:
        return json.loads(text)
    except Exception:
        return None

def _messages_is_valid(ms):
    if not isinstance(ms, list) or not ms:
        return False
    for m in ms:
        if not isinstance(m, dict):
            return False
        if m.get("role") not in ("user", "assistant", "system"):
            return False
        # Para la ENTRADA del cliente exigimos string (simple):
        if not isinstance(m.get("content"), str):
            return False
    return True

def _extract_text_from_message_content(content) -> str:
    """
    OpenAI puede devolver:
    - str
    - list[ {type: "text", text: "..."} , ... ]
    - None
    """
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict) and p.get("type") == "text":
                t = p.get("text") or ""
                if isinstance(t, str):
                    parts.append(t)
        return "\n".join(parts).strip()
    return ""

class ChatBotView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        body = request.data or {}

        messages = body.get("messages")
        max_tokens = body.get("max_tokens")  # opcional
        temperature = body.get("temperature", 0.3)

        # 1) Validación de entrada
        if not _messages_is_valid(messages):
            return Response(
                {"detail": "El campo 'messages' debe ser una lista de objetos {role, content} no vacía."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Evita system duplicado desde el cliente (nosotros ya agregamos uno)
        messages = [m for m in messages if m.get("role") != "system"]

        # 2) API key
        api_key = (getattr(settings, "OPENAI_API_KEY", "") or "").strip()
        if not api_key:
            return Response(
                {
                    "detail": "OPENAI_API_KEY no está configurada en el backend.",
                    "hint": "Agrega OPENAI_API_KEY=... en el .env y reinicia el servidor.",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # 3) Payload
        payload = {
            "model": OPENAI_MODEL,
            "temperature": float(temperature),
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages,
        }
        if isinstance(max_tokens, int) and max_tokens > 0:
            payload["max_tokens"] = max_tokens

        # 4) Llamada a OpenAI
        try:
            resp = requests.post(
                OPENAI_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=30,
            )
        except Timeout:
            return Response({"detail": "Tiempo de espera agotado al llamar a OpenAI."},
                            status=status.HTTP_504_GATEWAY_TIMEOUT)
        except ReqConnectionError:
            return Response({"detail": "No se pudo conectar con OpenAI. Verifica salida a Internet/proxy."},
                            status=status.HTTP_502_BAD_GATEWAY)
        except RequestException as e:
            return Response({"detail": f"Error de red al llamar a OpenAI: {str(e)}"},
                            status=status.HTTP_502_BAD_GATEWAY)

        # 5) No-200 (incluye 429)
        if resp.status_code != 200:
            up = _safe_json(resp.text) or {}
            err = up.get("error") if isinstance(up, dict) else None
            payload_err = {
                "detail": "Error al llamar a OpenAI",
                "upstream_status": resp.status_code,
                "openai_error": err,
            }
            if DEBUG_FLAG:
                payload_err["upstream_body"] = resp.text[:2000]
                payload_err["model"] = OPENAI_MODEL
                payload_err["messages_len"] = len(messages)
            http_code = status.HTTP_429_TOO_MANY_REQUESTS if resp.status_code == 429 else status.HTTP_502_BAD_GATEWAY
            return Response(payload_err, status=http_code)

        # 6) Éxito → parseo robusto
        try:
            data = resp.json()
            choices = data.get("choices", [])
            if not choices:
                if DEBUG_FLAG:
                    return Response({"detail": "OpenAI no devolvió 'choices'.", "raw": data},
                                    status=status.HTTP_502_BAD_GATEWAY)
                return Response({"detail": "OpenAI no devolvió 'choices'."},
                                status=status.HTTP_502_BAD_GATEWAY)

            msg = choices[0].get("message") or {}
            content_raw = msg.get("content")

            # ⬇️ soporta string o lista de partes
            content = _extract_text_from_message_content(content_raw)

            if DEBUG_FLAG:
                # Logs mínimos para verificar qué vino
                print("[AI_CHAT] status=200; finish_reason=",
                      choices[0].get("finish_reason"),
                      "; has_tool_calls=", bool(msg.get("tool_calls")),
                      "; type(content_raw)=", type(content_raw).__name__,
                      "; len(content)=", len(content))

            if not content:
                # Fallback amigable
                content = "No recibí texto del modelo. Intenta reformular tu pregunta."

            usage = data.get("usage")
            return Response({"reply": content, "usage": usage}, status=200)

        except Exception as e:
            if DEBUG_FLAG:
                print("[AI_CHAT] Parse error:", repr(e), " | upstream body:", resp.text[:500])
            return Response(
                {
                    "detail": "No se pudo interpretar la respuesta de OpenAI.",
                    "raw": resp.text[:1000] if DEBUG_FLAG else "Habilita DEBUG para ver el cuerpo.",
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
