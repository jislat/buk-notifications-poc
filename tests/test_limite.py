"""Límite diario por persona, sumando a todos los equipos."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg

import ayuda
from ayuda import ANA, PEDRO, rows
from central import Recipient, config, repository, worker


def definition(**changes):
    return ayuda.definition(**{"category": "general", **changes})


COUNT = "SELECT status, count(*) FROM deliveries GROUP BY 1 ORDER BY 1"


def test_omite_lo_que_excede_y_guarda_el_motivo(conn, work):
    repository.set_daily_limit(conn, 1, 2)
    for number in range(3):
        definition(key=f"k{number}", team=f"equipo {number}").send([ANA], conn=conn, idempotency_id=uuid4())
    definition(key="otra").send([PEDRO], conn=conn, idempotency_id=uuid4())  # cada persona tiene su cupo
    work()
    assert rows(conn, COUNT) == [("sent", 3), ("skipped", 1)]
    assert rows(conn, "SELECT status_reason FROM deliveries WHERE status = 'skipped'") == [
        ("límite diario: máximo 2 por persona",)
    ]


def test_lo_critico_no_se_limita_ni_ocupa_cupo(conn, work):
    repository.set_daily_limit(conn, 1, 1)
    definition(key="alerta", category="security").send([ANA], conn=conn, idempotency_id=uuid4())
    definition(key="normal").send([ANA], conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, COUNT) == [("sent", 2)]


def test_dos_canales_y_los_reintentos_usan_un_solo_cupo(conn, work):
    repository.set_daily_limit(conn, 1, 1)
    person = Recipient(1, 1, "Luisa", {"email": "temporal@example.com", "slack": "U"})
    definition(category="survey").send([person], conn=conn, idempotency_id=uuid4())
    work()
    conn.execute("UPDATE deliveries SET next_attempt_at = now()")
    work()
    assert rows(conn, "SELECT channel, status, attempts FROM deliveries ORDER BY channel") == [
        ("email", "pending", 2), ("slack", "sent", 1)
    ]


def test_al_dia_siguiente_hay_cupo_de_nuevo(conn, work):
    repository.set_daily_limit(conn, 1, 1)
    definition(key="ayer").send([ANA], conn=conn, idempotency_id=uuid4())
    work()
    conn.execute("UPDATE notifications SET counted_at = counted_at - interval '1 day'")
    definition(key="hoy").send([ANA], conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, COUNT) == [("sent", 2)]


def test_varios_workers_no_exceden_el_limite(conn, monkeypatch):
    monkeypatch.setattr(config, "WORKER_BATCH", 5)
    repository.set_daily_limit(conn, 1, 3)
    for number in range(20):
        definition(key=f"k{number}").send([ANA], conn=conn, idempotency_id=uuid4())

    def one_worker(_):
        with psycopg.connect(config.DATABASE_URL, autocommit=True) as own, ThreadPoolExecutor(2) as pool:
            while worker.run_once(own, pool):
                pass

    with ThreadPoolExecutor(4) as workers:
        list(workers.map(one_worker, range(4)))
    assert rows(conn, COUNT) == [("sent", 3), ("skipped", 17)]


def test_solo_cuentan_los_que_salen(conn, work, monkeypatch):
    """Un aviso que falla por todos sus canales devuelve el cupo."""
    monkeypatch.setattr(config, "RETRY_BASE_SECONDS", 0)
    repository.set_daily_limit(conn, 1, 1)
    caido = Recipient(1, 1, "Ana", {"email": "temporal@example.com"})
    definition(key="falla").send([caido], conn=conn, idempotency_id=uuid4())
    while work():
        conn.execute("UPDATE deliveries SET next_attempt_at = now()")
    for key in ("sale", "excede"):
        definition(key=key).send([ANA], conn=conn, idempotency_id=uuid4())
        work()
    assert rows(conn, "SELECT type_key, d.status FROM deliveries d JOIN notifications n ON n.id = notification_id "
                      "ORDER BY d.id") == [("falla", "failed"), ("sale", "sent"), ("excede", "skipped")]


def test_mientras_se_reintenta_el_cupo_sigue_reservado(conn, work):
    repository.set_daily_limit(conn, 1, 1)
    caido = Recipient(1, 1, "Ana", {"email": "temporal@example.com"})
    definition(key="reintenta").send([caido], conn=conn, idempotency_id=uuid4())
    work()
    definition(key="otra").send([ANA], conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, COUNT) == [("pending", 1), ("skipped", 1)]


def test_si_sale_por_un_canal_cuenta(conn, work, monkeypatch):
    monkeypatch.setattr(config, "MAX_ATTEMPTS", 1)
    repository.set_daily_limit(conn, 1, 1)
    person = Recipient(1, 1, "Luisa", {"email": "temporal@example.com", "slack": "U"})
    definition(category="survey").send([person], conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, COUNT) == [("failed", 1), ("sent", 1)]
    assert rows(conn, "SELECT counted_at IS NOT NULL, failed_at FROM notifications") == [(True, None)]


def test_dos_workers_que_fallan_a_la_vez_devuelven_el_cupo(conn):
    person = Recipient(1, 1, "Luisa", {"email": "temporal@example.com", "slack": "U"})
    for turn in range(20):
        definition(key=f"k{turn}", category="survey").send([person], conn=conn, idempotency_id=uuid4())
        taken = repository.claim(conn, 10)

        def fail(delivery):
            with psycopg.connect(config.DATABASE_URL, autocommit=True) as own:
                repository.finish(own, delivery, "failed", detail="x")

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(fail, taken))
    assert rows(conn, "SELECT count(*) FROM notifications WHERE failed_at IS NULL") == [(0,)]
