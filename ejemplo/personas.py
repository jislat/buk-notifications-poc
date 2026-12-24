"""Módulo del equipo Personas."""
from collections.abc import Sequence
from datetime import date, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from central import Recipient, define_notification
from central.models import SendSummary

BirthNotification = define_notification(
    key="birthday",
    team="personas",
    category="celebration",
    title="¡Feliz cumpleaños, {first_name}!",
    body="Todo el equipo te desea un gran día.",
    priority="low",
)


def celebrate_birthdays(
    people: Sequence[Recipient], today: date, send_at: datetime | None = None,
    idempotency_id: UUID | None = None,
) -> SendSummary:
    # La tarea diaria no tiene un botón que cree el id: lo deriva del hecho, y sale igual si corre dos veces
    idempotency_id = idempotency_id or uuid5(NAMESPACE_URL, f"buk:birthday:{today.year}")
    return BirthNotification.send(
        recipients=people,
        data={"year": today.year},
        idempotency_id=idempotency_id,
        source="personas",
        triggered_by="tarea-diaria",
        send_at=send_at,
    )
