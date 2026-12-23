"""Módulo del equipo Personas."""
from collections.abc import Sequence
from datetime import date

from central import Recipient, define_notification
from central.models import SendSummary

BirthNotification = define_notification(
    key="birthday",
    team="personas",
    category="celebration",
    title="¡Feliz cumpleaños, {first_name}!",
    body="Todo el equipo te desea un gran día.",
    event_key="birthday:{year}",
    priority="low",
)


def celebrate_birthdays(people: Sequence[Recipient], today: date) -> SendSummary:
    return BirthNotification.send(
        recipients=people,
        data={"year": today.year},
        source="personas",
        triggered_by="tarea-diaria",
    )
