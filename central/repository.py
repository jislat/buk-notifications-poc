"""Todo el SQL de la central. No contiene reglas de negocio."""
import atexit
import json
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from . import config
from .models import Content, Message
from .policy import Plan


@dataclass(frozen=True)
class NewDelivery:
    notification_id: int
    plan: Plan
    content: Content
    priority: int


@dataclass(frozen=True)
class ClaimedDelivery:
    channel: str
    attempts: int  # identifica a quien tomó la fila
    message: Message


# Se abre en el primer uso, para que cada proceso del servidor tenga el suyo
_pool = ConnectionPool(
    config.DATABASE_URL,
    min_size=1,
    max_size=config.POOL_SIZE,
    timeout=config.POOL_TIMEOUT_SECONDS,
    check=ConnectionPool.check_connection,  # descarta las que cortó un reinicio de la base
    kwargs={"application_name": "central"},
    open=False,
)
atexit.register(_pool.close)


def connect() -> AbstractContextManager[psycopg.Connection]:
    """Presta una conexión del pool. Al salir del `with` confirma, o revierte si hubo un error."""
    _pool.open()
    return _pool.connection()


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


def record_repeats(
    conn: psycopg.Connection, request_id: int, idempotency_id: UUID, people: Sequence[tuple[int, str]], day: date
) -> None:
    """Deja constancia de lo que no se envió, en el historial del aviso anterior."""
    conn.execute(
        """INSERT INTO delivery_events (delivery_id, event, detail)
           SELECT previous.id, 'repeated',
                  CASE WHEN previous.same_id THEN 'mismo id de idempotencia' ELSE 'mismos datos el mismo día' END
                      || COALESCE(', la pidió ' || r.source, '')
           FROM notification_requests r
           CROSS JOIN unnest(%s::bigint[], %s::text[]) AS p(recipient_id, event_key)
           CROSS JOIN LATERAL (
               SELECT d.id, n.idempotency_id IS NOT DISTINCT FROM %s AS same_id
               FROM notifications n JOIN deliveries d ON d.notification_id = n.id
               WHERE n.company_id = r.company_id AND n.recipient_id = p.recipient_id AND n.type_key = r.type_key
                 AND n.failed_at IS NULL
                 AND (n.idempotency_id = %s OR n.event_key = p.event_key AND n.event_day = %s)
               ORDER BY same_id DESC, d.id LIMIT 1
           ) AS previous
           WHERE r.id = %s""",
        ([p[0] for p in people], [p[1] for p in people], idempotency_id, idempotency_id, day, request_id),
    )


def insert_notifications(
    conn: psycopg.Connection, request_id: int, idempotency_id: UUID, people: Sequence[tuple[int, str]], day: date,
    limited: bool,
) -> dict[int, int]:
    """Inserta una por persona y descarta las repetidas. Devuelve {recipient_id: id}."""
    rows = conn.execute(
        """INSERT INTO notifications (request_id, company_id, type_key, recipient_id, event_key,
                                      event_day, limited, idempotency_id)
           SELECT r.id, r.company_id, r.type_key, p.recipient_id, p.event_key, %s, %s, %s
           FROM notification_requests r,
                unnest(%s::bigint[], %s::text[]) AS p(recipient_id, event_key)
           WHERE r.id = %s
           ORDER BY p.recipient_id
           ON CONFLICT DO NOTHING
           RETURNING recipient_id, id""",
        (day, limited, idempotency_id, [p[0] for p in people], [p[1] for p in people], request_id),
    ).fetchall()
    return dict(rows)


def insert_deliveries(
    conn: psycopg.Connection, rows: Sequence[NewDelivery], send_at: datetime | None
) -> None:
    conn.execute(
        """WITH created AS (
               INSERT INTO deliveries
                   (notification_id, channel, address, payload, priority, status, status_reason,
                    fallback_order, next_attempt_at)
               SELECT *, COALESCE(%s::timestamptz, now()) FROM unnest(%s::bigint[], %s::text[], %s::text[], %s::jsonb[], %s::smallint[],
                                    %s::text[], %s::text[], %s::smallint[])
               RETURNING id, status, status_reason
           )
           INSERT INTO delivery_events (delivery_id, event, detail)
           SELECT id, CASE status WHEN 'pending' THEN 'queued' ELSE status END, status_reason
           FROM created""",
        (
            send_at,
            [r.notification_id for r in rows],
            [r.plan.channel for r in rows],
            [r.plan.address for r in rows],
            [Jsonb({"title": r.content.title, "body": r.content.body}) for r in rows],
            [r.priority for r in rows],
            [r.plan.status for r in rows],
            [r.plan.reason for r in rows],
            [r.plan.fallback_order for r in rows],
        ),
    )


# --- Worker --------------------------------------------------------------

def claim(conn: psycopg.Connection, limit: int) -> list[ClaimedDelivery]:
    """Toma envíos pendientes o abandonados. SKIP LOCKED reparte entre workers."""
    with conn.transaction():
        rows = conn.execute(
            """UPDATE deliveries SET
                   status = 'processing',
                   attempts = attempts + 1,
                   locked_until = now() + make_interval(secs => %s)
               WHERE id IN (
                   SELECT id FROM deliveries
                   WHERE status IN ('pending', 'processing')
                     AND ((status = 'pending' AND next_attempt_at <= now())
                       OR (status = 'processing' AND locked_until < now()))
                     AND channel NOT IN (SELECT key FROM channels WHERE paused_until > now())
                   ORDER BY priority, id
                   LIMIT %s
                   FOR UPDATE SKIP LOCKED
               )
               RETURNING id, channel, address, payload, attempts, priority""",
            (config.LEASE_SECONDS, limit),
        ).fetchall()
    rows.sort(key=lambda row: (row[5], row[0]))  # RETURNING no garantiza el orden
    return [
        ClaimedDelivery(channel, attempts, Message(id_, address, Content(**payload)))
        for id_, channel, address, payload, attempts, _ in rows
    ]


def over_daily_limit(conn: psycopg.Connection, delivery_id: int) -> int | None:
    """Ocupa un cupo del día para el aviso. Devuelve el límite si ya no quedan.

    Se reserva antes de enviar, para no exceder el límite con varios workers, y
    `release_if_failed` lo devuelve si no sale por ningún canal: solo cuentan los que llegan.

    Cuenta avisos, no entregas: el segundo canal, el respaldo y los reintentos
    de un mismo aviso usan el cupo que ya tiene.
    """
    row = conn.execute(
        """SELECT n.id, n.company_id, n.recipient_id, s.global_daily_limit, s.timezone
           FROM deliveries d
           JOIN notifications n ON n.id = d.notification_id
           JOIN company_settings s ON s.company_id = n.company_id
           WHERE d.id = %s AND n.limited AND n.counted_at IS NULL
             AND s.global_daily_limit IS NOT NULL""",
        (delivery_id,),
    ).fetchone()
    if not row:
        return None
    id_, company_id, recipient_id, limit, timezone = row
    with conn.transaction():
        # Un worker a la vez por persona: si dos contaran juntos, ambos creerían tener el último cupo
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{company_id}:{recipient_id}",)
        )
        allowed = conn.execute(
            """UPDATE notifications SET counted_at = COALESCE(counted_at, now())
               WHERE id = %s AND (counted_at IS NOT NULL OR (
                   SELECT count(*) FROM notifications
                   WHERE company_id = %s AND recipient_id = %s
                     AND counted_at >= date_trunc('day', now(), %s)
               ) < %s)""",
            (id_, company_id, recipient_id, timezone, limit),
        ).rowcount == 1
    return None if allowed else limit


def finish(
    conn: psycopg.Connection,
    delivery: ClaimedDelivery,
    status: str,
    *,
    detail: str | None = None,
    provider_message_id: str | None = None,
    retry_in: float = 0,
) -> bool:
    """Guarda el resultado y su evento juntos.

    Si `attempts` cambió, el plazo venció y otro worker retomó la fila: no se
    pisa su estado, pero el resultado queda en el historial.
    """
    with conn.transaction():
        updated = conn.execute(
            """UPDATE deliveries SET
                   status = %(status)s::text,
                   status_reason = CASE WHEN %(status)s::text = 'skipped'
                                        THEN %(detail)s::text ELSE status_reason END,
                   last_error = CASE WHEN %(status)s::text IN ('pending', 'failed')
                                     THEN %(detail)s::text ELSE last_error END,
                   provider_message_id = COALESCE(%(provider)s::text, provider_message_id),
                   sent_at = CASE WHEN %(status)s::text = 'sent' THEN now() ELSE sent_at END,
                   next_attempt_at = now() + make_interval(secs => %(retry_in)s),
                   locked_until = NULL
               WHERE id = %(id)s AND status = 'processing' AND attempts = %(attempts)s""",
            {
                "status": status, "detail": detail, "provider": provider_message_id,
                "retry_in": retry_in, "id": delivery.message.delivery_id,
                "attempts": delivery.attempts,
            },
        ).rowcount == 1
        event = "retry_scheduled" if status == "pending" else status
        conn.execute(
            "INSERT INTO delivery_events (delivery_id, event, detail) VALUES (%s, %s, %s)",
            (delivery.message.delivery_id, event if updated else f"late_{event}", detail),
        )
        if updated and status in ("skipped", "failed"):
            activate_fallback(conn, delivery, detail)
            release_if_failed(conn, delivery)
        elif updated and status == "sent":
            close_fallbacks(conn, delivery)
    return updated


def hold(conn: psycopg.Connection, delivery: ClaimedDelivery, reason: str | None) -> bool:
    """Devuelve el envío a la cola sin gastar el intento. Falso si tiene un respaldo que usar.

    Restar 1 a `attempts` es seguro: la próxima toma vuelve a sumar, así que nadie
    que haya perdido el plazo antes puede coincidir con ese número.
    """
    with conn.transaction():
        held = conn.execute(
            """UPDATE deliveries d SET status = 'pending', attempts = attempts - 1, last_error = %s,
                      next_attempt_at = now(), locked_until = NULL
               WHERE id = %s AND status = 'processing' AND attempts = %s
                 AND NOT EXISTS (SELECT FROM deliveries s
                                 WHERE s.notification_id = d.notification_id AND s.status = 'standby')""",
            (reason, delivery.message.delivery_id, delivery.attempts),
        ).rowcount == 1
        if held:
            conn.execute(
                "INSERT INTO delivery_events (delivery_id, event, detail) VALUES (%s, 'held', %s)",
                (delivery.message.delivery_id, reason),
            )
    return held


def activate_fallback(
    conn: psycopg.Connection, delivery: ClaimedDelivery, reason: str | None
) -> None:
    """Pone en cola el siguiente respaldo de la persona, si le queda alguno."""
    conn.execute(
        """WITH next AS (
               UPDATE deliveries SET status = 'pending', next_attempt_at = now(), status_reason = %(why)s
               WHERE id = (
                   SELECT s.id FROM deliveries s
                   JOIN deliveries d ON d.notification_id = s.notification_id
                   WHERE d.id = %(id)s AND s.status = 'standby'
                   ORDER BY s.fallback_order
                   LIMIT 1
                   FOR UPDATE OF s SKIP LOCKED
               )
               RETURNING id
           )
           INSERT INTO delivery_events (delivery_id, event, detail)
           SELECT id, 'activated', %(why)s FROM next""",
        {"id": delivery.message.delivery_id, "why": f"reemplaza a {delivery.channel}: {reason}"},
    )


def release_if_failed(conn: psycopg.Connection, delivery: ClaimedDelivery) -> None:
    """Si el aviso falló por todos sus canales, devuelve el cupo del día y permite volver a pedirlo."""
    # Con la fila tomada, dos workers que terminan a la vez los canales de un aviso se ven entre sí
    row = conn.execute(
        """SELECT id FROM notifications
           WHERE id = (SELECT notification_id FROM deliveries WHERE id = %s) FOR UPDATE""",
        (delivery.message.delivery_id,),
    ).fetchone()
    assert row
    conn.execute(
        """UPDATE notifications SET failed_at = now(), counted_at = NULL
           WHERE id = %(id)s
             AND EXISTS (SELECT FROM deliveries WHERE notification_id = %(id)s AND status = 'failed')
             AND NOT EXISTS (SELECT FROM deliveries WHERE notification_id = %(id)s
                             AND status IN ('standby', 'pending', 'processing', 'sent', 'delivered'))""",
        {"id": row[0]},
    )


def close_fallbacks(conn: psycopg.Connection, delivery: ClaimedDelivery) -> None:
    """La persona ya recibió el aviso: los respaldos en reserva ya no se requieren."""
    conn.execute(
        """WITH closed AS (
               UPDATE deliveries s SET status = 'unused', status_reason = %(why)s
               FROM deliveries d
               WHERE d.id = %(id)s AND s.notification_id = d.notification_id AND s.status = 'standby'
               RETURNING s.id
           )
           INSERT INTO delivery_events (delivery_id, event, detail)
           SELECT id, 'unused', %(why)s FROM closed""",
        {"id": delivery.message.delivery_id, "why": f"se envió por {delivery.channel}"},
    )


# --- Canales -------------------------------------------------------------

def disabled_channels(conn: psycopg.Connection) -> set[str]:
    return {key for key, in conn.execute("SELECT key FROM channels WHERE NOT enabled").fetchall()}


def set_channel(conn: psycopg.Connection, key: str, enabled: bool) -> None:
    conn.execute(
        """INSERT INTO channels (key, enabled) VALUES (%s, %s)
           ON CONFLICT (key) DO UPDATE
           SET enabled = EXCLUDED.enabled, paused_until = NULL, pause_reason = NULL""",
        (key, enabled),
    )


def pause_channel(conn: psycopg.Connection, key: str, seconds: float, reason: str | None) -> None:
    """Nadie toma envíos del canal por un rato. A diferencia de apagarlo, no omite nada."""
    conn.execute(
        """INSERT INTO channels (key, enabled, paused_until, pause_reason)
           VALUES (%s, true, now() + make_interval(secs => %s), %s)
           ON CONFLICT (key) DO UPDATE
           SET paused_until = EXCLUDED.paused_until, pause_reason = EXCLUDED.pause_reason""",
        (key, seconds, reason),
    )


def paused_channels(conn: psycopg.Connection) -> dict[str, str]:
    return dict(conn.execute(
        "SELECT key, COALESCE(pause_reason, '') FROM channels WHERE paused_until > now()"
    ).fetchall())


# --- Empresas ------------------------------------------------------------

def set_daily_limit(conn: psycopg.Connection, company_id: int, limit: int | None) -> None:
    """Máximo de avisos no críticos por persona al día. Con None, sin límite."""
    conn.execute(
        """INSERT INTO company_settings (company_id, global_daily_limit) VALUES (%s, %s)
           ON CONFLICT (company_id) DO UPDATE SET global_daily_limit = EXCLUDED.global_daily_limit""",
        (company_id, limit),
    )


# --- Auditoría -----------------------------------------------------------

def history(
    conn: psycopg.Connection, company_id: int,
    recipient_id: int | None = None, status: str | None = None,
    request_ids: Sequence[int] | None = None,
    search: str | None = None, named: Sequence[int] = (),
) -> list[dict[str, Any]]:
    """Quién, cuándo, cómo, con qué contenido y qué pasó.

    Los últimos 100 envíos de una persona o, sin `recipient_id`, de la empresa.
    Con `request_ids`, solo los de esas llamadas a send(). Con `search`, los de las
    personas con ese texto en alguna dirección, o que estén en `named`.
    """
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """SELECT n.recipient_id, n.type_key, n.event_key, n.created_at, r.source, r.triggered_by,
                      d.id AS delivery_id, d.channel, d.address, d.status, d.status_reason,
                      d.last_error, d.attempts, d.sent_at, d.payload, d.provider_message_id,
                      d.status = 'pending' AND d.attempts = 0 AND d.next_attempt_at > now() AS scheduled,
                      d.next_attempt_at,
                      (SELECT json_agg(json_build_object(
                                  'event', e.event, 'detail', e.detail,
                                  'at', to_char(e.occurred_at AT TIME ZONE 'UTC',
                                                'YYYY-MM-DD HH24:MI:SS "UTC"'))
                              ORDER BY e.occurred_at, e.id)
                       FROM delivery_events e WHERE e.delivery_id = d.id) AS events
               FROM notifications n
               JOIN notification_requests r ON r.id = n.request_id
               JOIN deliveries d ON d.notification_id = n.id
               WHERE n.company_id = %(company)s
                 AND (%(recipient)s::bigint IS NULL OR n.recipient_id = %(recipient)s)
                 AND (%(status)s::text IS NULL OR d.status = %(status)s)
                 AND (%(requests)s::bigint[] IS NULL OR n.request_id = ANY(%(requests)s))
                 AND (%(search)s::text IS NULL OR n.recipient_id = ANY(%(named)s::bigint[])
                      OR n.recipient_id IN (
                          SELECT other.recipient_id FROM notifications other
                          JOIN deliveries o ON o.notification_id = other.id
                          WHERE other.company_id = %(company)s
                            AND strpos(lower(o.address), lower(%(search)s)) > 0))
               ORDER BY n.created_at DESC, d.id
               LIMIT 100""",
            {"company": company_id, "recipient": recipient_id, "status": status,
             "requests": None if request_ids is None else list(request_ids),
             "search": search, "named": list(named)},
        ).fetchall()
