"""Varios canales y jerarquía de respaldo."""
from uuid import uuid4

import pytest

from ayuda import definition, rows
from central import Recipient, policy, repository
from central.definition import DefinitionError
from central.policy import Route, plan, validate

ALL = {"email": "e", "whatsapp": "w", "sms": "s"}


def states(plans):
    return [(p.channel, p.status) for p in plans]


@pytest.mark.parametrize("addresses, expected", [
    (ALL, [("email", "pending"), ("whatsapp", "standby"), ("sms", "standby")]),
    ({"whatsapp": "w", "sms": "s"}, [("email", "no_address"), ("whatsapp", "pending"), ("sms", "standby")]),
    ({"sms": "s"}, [("email", "no_address"), ("sms", "pending")]),
    ({}, [("email", "no_address")]),
])
def test_plan_segun_las_direcciones(addresses, expected):
    assert states(plan("security", addresses)) == expected


def test_un_respaldo_inexistente_falla_al_iniciar(monkeypatch):
    definition()
    monkeypatch.setitem(policy.ROUTES, "survey", Route(("email",), fallback=("fax",)))
    with pytest.raises(DefinitionError, match="fax"):
        validate()


def alert(conn, **addresses):
    notification = definition(category="security")
    notification.send([Recipient(1, 1, "Ana", addresses)], conn=conn, idempotency_id=uuid4())


def test_baja_por_la_jerarquia_y_se_detiene_al_enviar(conn, work):
    alert(conn, **ALL)
    repository.set_channel(conn, "email", False)
    while work():
        pass
    assert rows(conn, "SELECT channel, status, status_reason FROM deliveries ORDER BY id") == [
        ("email", "skipped", "canal apagado"),
        ("whatsapp", "sent", "reemplaza a email: canal apagado"),
        ("sms", "unused", "se envió por whatsapp"),
    ]


def test_al_enviar_por_el_primer_canal_se_cierran_los_respaldos(conn, work):
    alert(conn, **ALL)
    work()
    assert rows(conn, "SELECT status FROM deliveries ORDER BY id") == [("sent",), ("unused",), ("unused",)]
    assert rows(conn, "SELECT detail FROM delivery_events WHERE event = 'unused'") == [("se envió por email",)] * 2


def test_no_usa_el_respaldo_mientras_queden_reintentos(conn, work):
    alert(conn, email="temporal@example.com", whatsapp="w")
    work()
    assert rows(conn, "SELECT status FROM deliveries ORDER BY id") == [("pending",), ("standby",)]
    for _ in range(4):
        conn.execute("UPDATE deliveries SET next_attempt_at = now()")
        work()
    assert rows(conn, "SELECT status FROM deliveries ORDER BY id") == [("failed",), ("pending",)]


def test_un_worker_atrasado_no_activa_el_respaldo(conn):
    alert(conn, **ALL)
    [slow] = repository.claim(conn, 1)
    conn.execute("UPDATE deliveries SET locked_until = now() - interval '1 second' WHERE locked_until IS NOT NULL")
    repository.claim(conn, 1)
    assert repository.finish(conn, slow, "failed", detail="tarde") is False
    assert rows(conn, "SELECT count(*) FROM deliveries WHERE status = 'standby'") == [(2,)]
