"""Caso de uso de envío: valida, ordena y guarda. Nunca llama a un proveedor."""
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg

from . import policy, repository
from .config import MAX_RECIPIENTS, TIMEZONE
from .definition import PRIORITIES, Notification
from .models import Recipient, SendSummary


def enqueue(
    notification: Notification,
    recipients: Sequence[Recipient],
    data: Mapping[str, Any],
    idempotency_id: UUID,
    source: str | None,
    triggered_by: str | None,
    send_at: datetime | None,
    conn: psycopg.Connection | None,
) -> SendSummary:
    if conn is None:
        with repository.connect() as own:
            return enqueue(notification, recipients, data, idempotency_id, source, triggered_by, send_at, own)

    if not isinstance(idempotency_id, UUID) or not idempotency_id.int:
        raise ValueError("idempotency_id debe ser un UUID")

    # Sin repetidos y en orden fijo: dos llamadas simultáneas con las mismas
    # personas en distinto orden se bloquearían entre sí (deadlock).
    people = [r for _, r in sorted({r.id: r for r in recipients}.items())]
    if not people:
        raise ValueError("send() necesita al menos un destinatario")
    if len(people) > MAX_RECIPIENTS:
        raise ValueError(f"send() acepta hasta {MAX_RECIPIENTS} destinatarios")
    if len({r.company_id for r in people}) > 1:
        raise ValueError("Todos los destinatarios deben ser de la misma empresa")
    if send_at and send_at.tzinfo is None:
        raise ValueError("send_at necesita zona horaria")

    # Se arma todo antes de escribir: si faltan datos, no se guarda nada
    rendered = {r.id: notification.render(r, data) for r in people}
    plans = {r.id: policy.plan(notification.category, r.addresses) for r in people}

    day = (send_at or datetime.now(ZoneInfo(TIMEZONE))).astimezone(ZoneInfo(TIMEZONE)).date()

    # Si ya hay una transacción abierta, esto es un savepoint dentro de ella
    with conn.transaction():
        request_id = repository.insert_request(
            conn, people[0].company_id, notification.key, source, triggered_by, data
        )
        # Una hora programada es intencional: 9:00 y 18:00 son dos avisos, no una repetición
        at = f" @ {send_at.astimezone(timezone.utc).isoformat()}" if send_at else ""
        subjects = [(r.id, rendered[r.id][1] + at) for r in people]
        created = repository.insert_notifications(
            conn, request_id, idempotency_id, subjects, day,
            limited=policy.route_for(notification.category).limited,
        )
        repeated = [(id_, subject) for id_, subject in subjects if id_ not in created]
        if repeated:
            repository.record_repeats(conn, request_id, idempotency_id, repeated, day)
        rows = [
            repository.NewDelivery(
                notification_id=created[r.id],
                plan=plan,
                content=rendered[r.id][0],
                priority=PRIORITIES[notification.priority],
            )
            for r in people if r.id in created
            for plan in plans[r.id]
        ]
        repository.insert_deliveries(conn, rows, send_at)

    return SendSummary(
        request_id=request_id,
        created=len(created),
        duplicates=len(people) - len(created),
        no_address=sum(row.plan.status == "no_address" for row in rows),
    )
