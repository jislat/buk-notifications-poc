"""Todo el SQL de la central. No contiene reglas de negocio."""
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import config
from .models import Content


@dataclass(frozen=True)
class NewDelivery:
    notification_id: int
    channel: str
    address: str | None
    content: Content
    priority: int


def connect() -> psycopg.Connection:
    return psycopg.connect(config.DATABASE_URL)


def create_schema(conn: psycopg.Connection) -> None:
    schema = (Path(__file__).parent / "schema.sql").read_bytes()
    with conn.transaction():
        conn.execute(schema)


# --- Envío ---------------------------------------------------------------

def insert_request(
    conn: psycopg.Connection, company_id: int, type_key: str,
    source: str | None, triggered_by: str | None, data: Mapping[str, Any],
) -> int:
    data_json = json.dumps(dict(data), default=str)  # las fechas se guardan como texto
    row = conn.execute(
        """INSERT INTO notification_requests (company_id, type_key, source, triggered_by, data)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (company_id, type_key, source, triggered_by, data_json),
    ).fetchone()
    assert row
    return row[0]


def insert_notifications(
    conn: psycopg.Connection, request_id: int, people: Sequence[tuple[int, str]]
) -> dict[int, int]:
    """Inserta una por persona y omite las repetidas. Devuelve {recipient_id: id}."""
    rows = conn.execute(
        """INSERT INTO notifications (request_id, company_id, type_key, recipient_id, event_key)
           SELECT r.id, r.company_id, r.type_key, p.recipient_id, p.event_key
           FROM notification_requests r,
                unnest(%s::bigint[], %s::text[]) AS p(recipient_id, event_key)
           WHERE r.id = %s
           ORDER BY p.recipient_id
           ON CONFLICT DO NOTHING
           RETURNING recipient_id, id""",
        ([p[0] for p in people], [p[1] for p in people], request_id),
    ).fetchall()
    return dict(rows)


def insert_deliveries(conn: psycopg.Connection, rows: Sequence[NewDelivery]) -> None:
    conn.execute(
        """WITH created AS (
               INSERT INTO deliveries
                   (notification_id, channel, address, payload, priority, status, status_reason)
               SELECT d.notification_id, d.channel, d.address, d.payload, d.priority,
                      CASE WHEN d.address IS NULL THEN 'skipped' ELSE 'pending' END,
                      CASE WHEN d.address IS NULL THEN 'sin dirección para el canal' END
               FROM unnest(%s::bigint[], %s::text[], %s::text[], %s::jsonb[], %s::smallint[])
                    AS d(notification_id, channel, address, payload, priority)
               RETURNING id, status, status_reason
           )
           INSERT INTO delivery_events (delivery_id, event, detail)
           SELECT id, CASE status WHEN 'pending' THEN 'queued' ELSE status END, status_reason
           FROM created""",
        (
            [r.notification_id for r in rows],
            [r.channel for r in rows],
            [r.address for r in rows],
            [Jsonb({"title": r.content.title, "body": r.content.body}) for r in rows],
            [r.priority for r in rows],
        ),
    )
