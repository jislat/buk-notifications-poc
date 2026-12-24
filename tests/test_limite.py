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
