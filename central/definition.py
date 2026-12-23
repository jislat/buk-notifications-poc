"""Parte 1.1: definir una notificación en un solo lugar, sin mencionar canales."""
import string
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import psycopg

from .models import Content, Recipient, SendSummary

ALLOW_REPEATS = "__allow_repeats__"  # para tipos que sí pueden repetirse
PRIORITIES = {"high": 1, "normal": 5, "low": 9}

REGISTRY: dict[str, "Notification"] = {}


class DefinitionError(Exception):
    """La definición está mal escrita. Aparece al iniciar, no al enviar."""


class MissingVariables(ValueError):
    """Faltan datos para completar los textos."""


def _variables(template: str) -> set[str]:
    try:
        names = {name for _, name, _, _ in string.Formatter().parse(template) if name is not None}
    except ValueError as error:
        raise DefinitionError(f"Texto mal formado {template!r}: {error}") from error
    for name in names:
        if not name.isidentifier():
            raise DefinitionError(f"Variable inválida {{{name}}} en {template!r}")
    return names


@dataclass(frozen=True)
class Notification:
    key: str
    team: str
    category: str
    title: str
    body: str
    event_key: str
    priority: str

    def variables(self) -> set[str]:
        return _variables(self.title) | _variables(self.body) | _variables(self.event_key)

    def render(self, recipient: Recipient, data: Mapping[str, Any]) -> tuple[Content, str]:
        """Devuelve el contenido y la clave que identifica al evento."""
        values = {**data, "first_name": recipient.first_name}
        missing = self.variables() - values.keys()
        if missing:
            raise MissingVariables(f"{self.key}: faltan {', '.join(sorted(missing))}")
        content = Content(self.title.format_map(values), self.body.format_map(values))
        if self.event_key == ALLOW_REPEATS:
            return content, str(uuid.uuid4())
        return content, self.event_key.format_map(values)

    def send(
        self,
        recipients: Sequence[Recipient],
        data: Mapping[str, Any] | None = None,
        *,
        source: str | None = None,
        triggered_by: str | None = None,
        conn: psycopg.Connection | None = None,
    ) -> SendSummary:
        """Parte 1.2. Con `conn`, comparte la transacción del evento de negocio."""
        from .service import enqueue  # aquí para evitar una importación circular

        return enqueue(self, recipients, data or {}, source, triggered_by, conn)


def define_notification(
    *,
    key: str,
    team: str,
    category: str,
    title: str,
    body: str,
    event_key: str,
    priority: str = "normal",
) -> Notification:
    notification = Notification(key, team, category, title, body, event_key, priority)
    for name in ("key", "team", "category", "title", "body", "event_key"):
        if not getattr(notification, name).strip():
            raise DefinitionError(f"{key or 'sin clave'}: falta {name}")
    if priority not in PRIORITIES:
        raise DefinitionError(f"{key}: la prioridad {priority!r} no existe")
    if key in REGISTRY:
        raise DefinitionError(f"La clave {key!r} ya está definida")
    notification.variables()  # valida los textos
    REGISTRY[key] = notification
    return notification
