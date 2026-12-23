"""Caso de uso de envío: valida, ordena y guarda. Nunca llama a un proveedor."""
from collections.abc import Mapping, Sequence
from typing import Any

import psycopg

from . import policy, repository
from .config import MAX_RECIPIENTS
from .definition import PRIORITIES, Notification
from .models import Recipient, SendSummary


def enqueue(
    notification: Notification,
    recipients: Sequence[Recipient],
    data: Mapping[str, Any],
    source: str | None,
    triggered_by: str | None,
    conn: psycopg.Connection | None,
) -> SendSummary:
    if conn is None:
        with repository.connect() as own:
            return enqueue(notification, recipients, data, source, triggered_by, own)

    # Sin repetidos y en orden fijo: dos llamadas simultáneas con las mismas
    # personas en distinto orden se bloquearían entre sí (deadlock).
    people = [r for _, r in sorted({r.id: r for r in recipients}.items())]
    if not people:
        raise ValueError("send() necesita al menos un destinatario")
    if len(people) > MAX_RECIPIENTS:
        raise ValueError(f"send() acepta hasta {MAX_RECIPIENTS} destinatarios")
    if len({r.company_id for r in people}) > 1:
        raise ValueError("Todos los destinatarios deben ser de la misma empresa")

    # Se arma todo antes de escribir: si faltan datos, no se guarda nada
    rendered = {r.id: notification.render(r, data) for r in people}
    plans = {r.id: policy.plan(notification.category, r.addresses) for r in people}

    # Si ya hay una transacción abierta, esto es un savepoint dentro de ella
    with conn.transaction():
        request_id = repository.insert_request(
            conn, people[0].company_id, notification.key, source, triggered_by, data
        )
        created = repository.insert_notifications(
            conn, request_id, [(r.id, rendered[r.id][1]) for r in people],
            limited=policy.route_for(notification.category).limited,
        )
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
        repository.insert_deliveries(conn, rows)

    return SendSummary(
        request_id=request_id,
        created=len(created),
        duplicates=len(people) - len(created),
        no_address=sum(row.plan.status == "no_address" for row in rows),
    )
