"""Parte 1.1: definir una notificación en un solo lugar, sin mencionar canales."""
import hashlib
import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg

from .models import Content, Recipient, SendSummary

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
    priority: str
    unique_by: tuple[str, ...] = ()

    def variables(self) -> set[str]:
        return _variables(self.title) | _variables(self.body)

    def render(self, recipient: Recipient, data: Mapping[str, Any]) -> tuple[Content, str]:
        """Devuelve el contenido y de qué trata, para reconocer una repetición."""
        values = {**data, "first_name": recipient.first_name}
        missing = self.variables() - values.keys()
        if missing:
            raise MissingVariables(f"{self.key}: faltan {', '.join(sorted(missing))}")
        content = Content(self.title.format_map(values), self.body.format_map(values))
        # Sin `unique_by`, dos avisos son el mismo si coinciden todos sus datos
        empty = [name for name in self.unique_by if data.get(name) in (None, "")]
        if empty:
            raise MissingVariables(f"{self.key}: unique_by necesita un valor en {', '.join(empty)}")
        subject = ", ".join(f"{name}={data[name]}" for name in sorted(self.unique_by or data))
        if len(subject) > 200:
            subject = hashlib.sha256(subject.encode()).hexdigest()
        return content, subject

    def send(
        self,
        recipients: Sequence[Recipient],
        data: Mapping[str, Any] | None = None,
        *,
        source: str | None = None,
        triggered_by: str | None = None,
        send_at: datetime | None = None,
        conn: psycopg.Connection | None = None,
    ) -> SendSummary:
        """Parte 1.2. Con `conn`, comparte la transacción del evento de negocio.

        Con `send_at`, sale en esa fecha y hora. Sin ella, de inmediato.
        """
        from .service import enqueue  # aquí para evitar una importación circular

        return enqueue(self, recipients, data or {}, source, triggered_by, send_at, conn)


def define_notification(
    *,
    key: str,
    team: str,
    category: str,
    title: str,
    body: str,
    priority: str = "normal",
    unique_by: tuple[str, ...] = (),
) -> Notification:
    """Qué se comunica. No dice por dónde, cuándo ni cada cuánto.

    `unique_by` nombra los datos que identifican el hecho, como ("login_id",). El mismo id
    nunca crea otro aviso para esa persona, aunque cambien los demás datos o el día.
    """
    notification = Notification(key, team, category, title, body, priority, unique_by)
    for name in ("key", "team", "category", "title", "body"):
        if not getattr(notification, name).strip():
            raise DefinitionError(f"{key or 'sin clave'}: falta {name}")
    if priority not in PRIORITIES:
        raise DefinitionError(f"{key}: la prioridad {priority!r} no existe")
    if not isinstance(unique_by, tuple) or not all(isinstance(n, str) and n.isidentifier() for n in unique_by):
        raise DefinitionError(f'{key}: unique_by es una tupla de nombres, como ("login_id",)')
    if key in REGISTRY:
        raise DefinitionError(f"La clave {key!r} ya está definida")
    notification.variables()  # valida los textos
    REGISTRY[key] = notification
    return notification
