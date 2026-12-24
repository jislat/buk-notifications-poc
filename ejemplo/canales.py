"""Canales inventados para la demo: Slack, WhatsApp y SMS.

Muestran cómo se agrega un canal desde fuera de la central, sin cambiar ninguna
definición. Ninguno envía de verdad: dejan el texto en `outbox/`.
"""
import time
from collections.abc import Callable
from pathlib import Path

from central import config
from central.channels import CHANNELS, Channel
from central.models import Content, Message, SendResult
from central.policy import ROUTES, Route


class SimulatedChannel(Channel):
    def __init__(self, key: str, write: Callable[[Content], str]) -> None:
        self.key = key
        self.write = write  # cada canal muestra el mismo contenido a su manera

    def send(self, message: Message) -> SendResult:
        time.sleep(config.FAKE_LATENCY_SECONDS)
        if config.OUTBOX_DIR:
            outbox = Path(config.OUTBOX_DIR)
            outbox.mkdir(exist_ok=True)
            text = f"Para: {message.address}\n\n{self.write(message.content)}\n"
            (outbox / f"{message.delivery_id}-{self.key}.txt").write_text(text, encoding="utf-8")
        return SendResult(ok=True, provider_message_id=f"{self.key}-{message.delivery_id}")


for channel in (
    SimulatedChannel("slack", lambda content: f"*{content.title}*\n{content.body}"),
    SimulatedChannel("whatsapp", lambda content: f"{content.title}\n\n{content.body}"),
    SimulatedChannel("sms", lambda content: f"{content.title}. {content.body}"[:160]),
):
    CHANNELS[channel.key] = channel

ROUTES["survey"] = Route(("email", "slack"))  # por los dos a la vez
ROUTES["security"] = Route(("email",), fallback=("whatsapp", "sms"), limited=False)  # jerarquía
ROUTES["general"] = Route(("email",))
