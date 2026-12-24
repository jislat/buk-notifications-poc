"""Parte 1.2: send() valida, deduplica y encola."""
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest

from ayuda import ANA, PEDRO, YEAR, definition, rows
from central import Recipient, config
from central.definition import MissingVariables
from ejemplo.clima import create_survey
from ejemplo.personas import BirthNotification


def test_funciona_sin_entregar_conexion(conn):
    assert BirthNotification.send(recipients=[ANA], data=YEAR, idempotency_id=uuid4()).created == 1


def test_llamar_dos_veces_no_duplica(conn):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    summary = BirthNotification.send([ANA, PEDRO, PEDRO], YEAR, conn=conn, idempotency_id=uuid4())
    assert (summary.created, summary.duplicates) == (1, 1)
    assert rows(conn, "SELECT count(*) FROM deliveries") == [(2,)]


def test_misma_clave_en_otra_empresa_si_se_envia(conn):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    other = Recipient(1, 2, "Ana", {"email": "ana@otra.com"})
    assert BirthNotification.send([other], YEAR, conn=conn, idempotency_id=uuid4()).created == 1


def test_faltan_datos_no_guarda_nada(conn):
    with pytest.raises(MissingVariables, match="year"):
        definition(body="{year}").send([ANA], conn=conn, idempotency_id=uuid4())
    assert rows(conn, "SELECT count(*) FROM notification_requests") == [(0,)]


def test_persona_sin_correo_queda_registrada(conn):
    BirthNotification.send([Recipient(9, 1, "Sofía")], YEAR, conn=conn, idempotency_id=uuid4())
    assert rows(conn, "SELECT status, status_reason FROM deliveries") == [
        ("no_address", "falta la dirección de email")
    ]


def test_si_se_revierte_el_negocio_no_queda_aviso(conn):
    with pytest.raises(RuntimeError):
        with conn.transaction():
            create_survey(conn, "Clima", "2026-12-31", [ANA], "jefa", uuid4())
            raise RuntimeError("falla posterior")
    assert rows(conn, "SELECT count(*) FROM surveys") == [(0,)]
    assert rows(conn, "SELECT count(*) FROM deliveries") == [(0,)]


def test_llamadas_simultaneas_en_orden_inverso_no_se_bloquean(conn):
    people = [Recipient(i, 1, "P", {"email": "p@example.com"}) for i in range(300)]
    errors, start = [], threading.Barrier(2)

    def call(recipients):
        try:
            with psycopg.connect(config.DATABASE_URL, autocommit=True) as own:
                for year in range(10):
                    start.wait()
                    BirthNotification.send(recipients, {"year": year}, conn=own, idempotency_id=uuid4())
        except Exception as error:
            errors.append(error)
            start.abort()

    threads = [threading.Thread(target=call, args=(p,)) for p in (people, people[::-1])]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert rows(conn, "SELECT count(*) FROM deliveries") == [(3000,)]


def test_muchas_llamadas_a_la_vez_reutilizan_pocas_conexiones(conn):
    """Sin pool, 200 llamadas simultáneas superan las 100 conexiones de PostgreSQL."""
    people = [Recipient(number, 1, "P", {"email": "p@example.com"}) for number in range(400)]
    with ThreadPoolExecutor(200) as threads:
        created = [s.created for s in threads.map(lambda p: BirthNotification.send([p], YEAR, idempotency_id=uuid4()), people)]
    assert created == [1] * 400
    [(used,)] = rows(conn, """SELECT count(*) FROM pg_stat_activity
                              WHERE application_name = 'central' AND datname = current_database()""")
    assert 0 < used <= config.POOL_SIZE
