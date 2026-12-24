"""Worker: reparto, reintentos y resultados."""
import psycopg
from uuid import uuid4

from ayuda import ANA, PEDRO, YEAR, definition, rows
from central import Recipient, config, policy, repository
from central.channels import CHANNELS
from central.models import SendResult
from ejemplo.personas import BirthNotification


def test_envio_completo(conn, work):
    BirthNotification.send([ANA, PEDRO], YEAR, conn=conn, idempotency_id=uuid4())
    assert rows(conn, "SELECT DISTINCT status FROM deliveries") == [("pending",)]
    work()
    assert rows(conn, "SELECT DISTINCT status FROM deliveries") == [("sent",)]
    events = rows(conn, "SELECT event FROM delivery_events WHERE delivery_id = 1 ORDER BY id")
    assert events == [("queued",), ("sent",)]


def test_dos_workers_no_toman_lo_mismo(conn):
    people = [Recipient(i, 1, "P", {"email": "p@example.com"}) for i in range(10)]
    BirthNotification.send(people, YEAR, conn=conn, idempotency_id=uuid4())
    with psycopg.connect(config.DATABASE_URL) as other:
        with other.transaction():
            # Otro worker tiene 6 filas bloqueadas y aún no confirma
            other.execute("SELECT 1 FROM deliveries ORDER BY id LIMIT 6 FOR UPDATE")
            claimed = repository.claim(conn, 100)
    assert [c.message.delivery_id for c in claimed] == [7, 8, 9, 10]


def test_error_temporal_reintenta_y_luego_falla(conn, work):
    person = Recipient(1, 1, "Luisa", {"email": "temporal@example.com"})
    BirthNotification.send([person], YEAR, conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, "SELECT status, next_attempt_at > now() FROM deliveries") == [("pending", True)]
    assert work() == 0  # respeta la espera
    for _ in range(4):
        conn.execute("UPDATE deliveries SET next_attempt_at = now()")
        work()
    assert rows(conn, "SELECT status, attempts FROM deliveries") == [("failed", 5)]


def test_error_definitivo_no_reintenta(conn, work):
    person = Recipient(1, 1, "Mario", {"email": "invalido@example.com"})
    BirthNotification.send([person], YEAR, conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, "SELECT status, attempts FROM deliveries") == [("failed", 1)]


def test_apagar_canal_detiene_lo_encolado_sin_reiniciar(conn, work):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    repository.set_channel(conn, "email", False)
    work()
    assert rows(conn, "SELECT status, status_reason FROM deliveries") == [("skipped", "canal apagado")]
    repository.set_channel(conn, "email", True)
    BirthNotification.send([PEDRO], YEAR, conn=conn, idempotency_id=uuid4())
    work()
    assert rows(conn, "SELECT status FROM deliveries ORDER BY id") == [("skipped",), ("sent",)]


def test_worker_que_perdio_el_plazo_no_pisa_al_otro(conn):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    [slow] = repository.claim(conn, 1)
    conn.execute("UPDATE deliveries SET locked_until = now() - interval '1 second'")
    [fast] = repository.claim(conn, 1)
    assert repository.finish(conn, slow, "failed", detail="tarde") is False
    assert rows(conn, "SELECT status, last_error FROM deliveries") == [("processing", None)]
    assert repository.finish(conn, fast, "sent") is True
    events = rows(conn, "SELECT event FROM delivery_events ORDER BY id")
    assert events == [("queued",), ("late_failed",), ("sent",)]


def test_lo_urgente_sale_primero(conn):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    definition(key="alerta", title="Alerta", category="security", priority="high").send([PEDRO], conn=conn, idempotency_id=uuid4())
    assert repository.claim(conn, 1)[0].message.content.title == "Alerta"


def test_agregar_un_canal_no_cambia_la_definicion(conn, work, monkeypatch):
    received = []

    class TeamsChannel:
        key = "teams"

        def send(self, message):
            received.append((message.address, message.content.title))
            return SendResult(ok=True)

    monkeypatch.setitem(CHANNELS, "teams", TeamsChannel())
    monkeypatch.setitem(policy.ROUTES, "celebration", policy.Route(("email", "teams")))
    person = Recipient(1, 1, "Ana", {"email": "ana@example.com", "teams": "ana"})
    BirthNotification.send([person], YEAR, conn=conn, idempotency_id=uuid4())
    work()
    assert received == [("ana", "¡Feliz cumpleaños, Ana!")]
    assert rows(conn, "SELECT channel, status FROM deliveries ORDER BY channel") == [
        ("email", "sent"), ("teams", "sent")
    ]
