"""Módulo del equipo Seguridad: un aviso crítico, que sale antes que los demás."""
from collections.abc import Sequence
from uuid import UUID

import psycopg

from central import Recipient, define_notification
from central.models import SendSummary

LoginNotification = define_notification(
    key="new_login",
    team="seguridad",
    category="security",
    title="Nuevo inicio de sesión desde {city}",
    body="Hola {first_name}, si no fuiste tú, cambia tu contraseña.",
    priority="high",
)


def alert_new_login(
    people: Sequence[Recipient], city: str, login_id: UUID, conn: psycopg.Connection | None = None
) -> SendSummary:
    return LoginNotification.send(
        recipients=people,
        data={"city": city, "login_id": str(login_id)},
        idempotency_id=login_id,  # el inicio de sesión ya tiene un UUID
        source="seguridad",
        triggered_by="inicio-de-sesion",
        conn=conn,
    )
