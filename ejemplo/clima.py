"""Módulo del equipo Clima: el aviso comparte la transacción del negocio."""
from collections.abc import Sequence
from uuid import UUID

import psycopg

from central import Recipient, define_notification

SurveyNotification = define_notification(
    key="survey_invite",
    team="clima",
    category="survey",
    title="Tienes una encuesta pendiente: {survey_name}",
    body="Hola {first_name}, puedes responderla hasta el {deadline}.",
)


def create_survey(
    conn: psycopg.Connection,
    name: str,
    deadline: str,
    participants: Sequence[Recipient],
    user: str,
    idempotency_id: UUID,
) -> int:
    """La web y la API llaman a esta misma función, así que ambas notifican."""
    with conn.transaction():
        row = conn.execute(
            "INSERT INTO surveys (name, deadline) VALUES (%s, %s) RETURNING id", (name, deadline)
        ).fetchone()
        assert row
        SurveyNotification.send(
            recipients=participants,
            data={"survey_id": row[0], "survey_name": name, "deadline": deadline},
            idempotency_id=idempotency_id,
            source="clima",
            triggered_by=user,
            conn=conn,
        )
    return row[0]


def create_schema(conn: psycopg.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS surveys (
               id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
               name text NOT NULL,
               deadline date NOT NULL
           )"""
    )
