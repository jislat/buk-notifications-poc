"""Adaptador de correo: arma el mensaje y lo entrega a SendGrid o al simulador."""
import html
import json
import string
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .. import config
from ..models import Message, SendResult
from .base import Channel

TEMPLATE = string.Template((Path(__file__).parent / "email.html").read_text(encoding="utf-8"))
SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"
TEST_DOMAIN = "@example.com"  # reservado para ejemplos: no existe nadie ahí, así que nunca sale de verdad


def build_email(message: Message) -> dict[str, Any]:
    """Cuerpo de la petición a SendGrid. Los textos se escapan en el HTML."""
    body_html = TEMPLATE.substitute(
        title=html.escape(message.content.title),
        body=html.escape(message.content.body).replace("\n", "<br>"),
    )
    return {
        "personalizations": [{
            "to": [{"email": message.address}],
            # Vuelve en el webhook y permite ubicar la entrega
            "custom_args": {"delivery_id": str(message.delivery_id)},
        }],
        "from": {"email": config.EMAIL_FROM},
        "subject": message.content.title,
        "content": [
            {"type": "text/plain", "value": message.content.body},
            {"type": "text/html", "value": body_html},
        ],
    }


class EmailChannel(Channel):
    key = "email"

    def send(self, message: Message) -> SendResult:
        email = build_email(message)
        if config.EMAIL_PROVIDER == "sendgrid" and not message.address.endswith(TEST_DOMAIN):
            return self._sendgrid(email)
        return self._fake(message, email)

    def _sendgrid(self, email: dict[str, Any]) -> SendResult:
        request = urllib.request.Request(
            SENDGRID_URL,
            data=json.dumps(email).encode(),
            headers={
                "Authorization": f"Bearer {config.SENDGRID_API_KEY}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return SendResult(ok=True, provider_message_id=response.headers.get("X-Message-Id"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            return SendResult(
                ok=False,
                error=f"HTTP {error.code}: {detail}",
                retryable=error.code == 429 or error.code >= 500,  # un correo inválido no se arregla solo
                channel_down=error.code in (401, 403),  # clave o remitente rechazados
            )
        except OSError as error:  # incluye timeouts y fallas de red
            return SendResult(ok=False, error=str(error), retryable=True)

    def _fake(self, message: Message, email: dict[str, Any]) -> SendResult:
        """Simula al proveedor. La dirección permite provocar errores en la demo."""
        time.sleep(config.FAKE_LATENCY_SECONDS)
        if message.address.startswith("temporal@"):
            return SendResult(ok=False, error="HTTP 503 simulado", retryable=True)
        if message.address.startswith("invalido@"):
            return SendResult(ok=False, error="HTTP 400 simulado: correo inválido")
        if config.OUTBOX_DIR:
            outbox = Path(config.OUTBOX_DIR)
            outbox.mkdir(exist_ok=True)
            html_body = email["content"][1]["value"]
            (outbox / f"{message.delivery_id}.html").write_text(html_body, encoding="utf-8")
        return SendResult(ok=True, provider_message_id=f"fake-{message.delivery_id}")
