"""La central reconoce sola un aviso repetido, y envíos con fecha y hora."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from uuid import UUID, uuid4

import pytest

from ayuda import ANA, definition, rows
from central import Recipient, config, repository


def test_mismos_datos_el_mismo_dia_es_un_solo_aviso(conn):
    notification = definition()

    def created(data):
        return notification.send([ANA], data, conn=conn, idempotency_id=uuid4()).created

    assert created({"days": 5, "type": "legal"}) == 1
    assert created({"type": "legal", "days": 5}) == 0  # en otro orden
    assert created({"days": 6, "type": "legal"}) == 1
    conn.execute("UPDATE notifications SET event_day = event_day - 1")
    assert created({"days": 5, "type": "legal"}) == 1  # otro día


def test_la_repeticion_queda_en_el_historial(conn, work):
    notification = definition(category="general")
    notification.send([ANA], conn=conn, idempotency_id=uuid4())
    work()
    notification.send([ANA], source="api", conn=conn, idempotency_id=uuid4())
    [row] = repository.history(conn, 1, 1)
    last = row["events"][-1]
    assert (last["event"], last["detail"]) == ("repeated", "mismos datos el mismo día, la pidió api")


def test_llamadas_a_la_vez_dejan_pasar_una(conn):
    notification = definition()
    with ThreadPoolExecutor(20) as threads:
        created = [s.created for s in threads.map(
            lambda _: notification.send([ANA], {"course": "Excel"}, idempotency_id=uuid4()), range(40))]
    assert sum(created) == 1


def test_sale_recien_en_su_fecha(conn, work):
    send_at = datetime.now(timezone.utc) + timedelta(hours=1)
    definition(category="general").send([ANA], send_at=send_at, conn=conn, idempotency_id=uuid4())
    assert work() == 0
    [row] = repository.history(conn, 1, 1)
    assert row["scheduled"] and row["next_attempt_at"] == send_at
    conn.execute("UPDATE deliveries SET next_attempt_at = now()")
    work()
    assert rows(conn, "SELECT status FROM deliveries") == [("sent",)]


def test_la_fecha_necesita_zona_horaria(conn):
    with pytest.raises(ValueError, match="zona horaria"):
        definition().send([ANA], send_at=datetime(2027, 1, 1, 9), conn=conn, idempotency_id=uuid4())


def test_programado_a_otra_hora_no_es_repetido(conn):
    notification = definition()
    morning = datetime(2027, 1, 4, 9, tzinfo=ZoneInfo("America/Santiago"))
    hours = [morning, morning, morning.astimezone(timezone.utc), morning.replace(hour=18)]
    assert [notification.send([ANA], send_at=at, conn=conn, idempotency_id=uuid4()).created for at in hours] == [1, 0, 0, 1]


def test_apretar_muchas_veces_el_boton_crea_un_solo_aviso(conn):
    notification, same = definition(), uuid4()
    with ThreadPoolExecutor(20) as threads:  # el mismo id, con un dato que cambia en cada llamada
        created = [s.created for s in threads.map(
            lambda n: notification.send([ANA], {"time": n}, idempotency_id=same), range(40))]
    assert sum(created) == 1


def test_el_id_no_vence_y_otro_id_es_otro_aviso(conn):
    notification, same = definition(category="general"), uuid4()

    def created(day, id_, **options):
        return notification.send([ANA], {"day": day}, idempotency_id=id_, conn=conn, **options).created

    assert created(1, same) == 1
    conn.execute("UPDATE notifications SET event_day = event_day - 365")
    assert created(2, same, send_at=datetime.now(timezone.utc) + timedelta(days=30)) == 0
    assert created(3, same, source="web") == 0
    [row] = repository.history(conn, 1, 1)
    assert row["events"][-1]["detail"] == "mismo id de idempotencia, la pidió web"
    assert created(4, uuid4()) == 1


@pytest.mark.parametrize("bad", [None, "", "7f3a", UUID(int=0)])
def test_sin_un_uuid_no_guarda_nada(conn, bad):
    with pytest.raises(ValueError, match="UUID"):
        definition().send([ANA], idempotency_id=bad, conn=conn)
    assert rows(conn, "SELECT count(*) FROM notification_requests") == [(0,)]


def test_actualiza_una_base_de_la_version_anterior(conn):
    definition(key="antes").send([ANA], {"login_id": "a1"}, idempotency_id=uuid4(), conn=conn)
    with conn.transaction():
        conn.execute("DROP INDEX notifications_same_id, notifications_same_data")
        conn.execute("ALTER TABLE notifications ALTER COLUMN event_day DROP NOT NULL")
        conn.execute("ALTER TABLE notifications DROP COLUMN idempotency_id, DROP COLUMN failed_at")
        conn.execute("UPDATE notifications SET event_day = NULL")
    repository.create_schema(conn)
    repository.create_schema(conn)
    assert rows(conn, "SELECT count(*) FROM notifications WHERE event_day IS NULL") == [(0,)]
    same = uuid4()
    assert [definition(key=key).send([ANA], idempotency_id=same, conn=conn).created for key in ("k1", "k2")] == [1, 1]


def test_lo_que_fallo_se_puede_volver_a_pedir(conn, work, monkeypatch):
    monkeypatch.setattr(config, "MAX_ATTEMPTS", 1)
    notification, same = definition(category="general"), uuid4()
    caido = Recipient(1, 1, "Ana", {"email": "temporal@example.com"})
    assert notification.send([caido], {"n": 1}, idempotency_id=same, conn=conn).created == 1
    assert notification.send([caido], {"n": 1}, idempotency_id=same, conn=conn).created == 0  # aún se intenta
    work()
    assert notification.send([ANA], {"n": 1}, idempotency_id=same, conn=conn).created == 1  # falló: se permite
    work()
    assert notification.send([ANA], {"n": 1}, idempotency_id=same, conn=conn).created == 0  # ya salió
    assert notification.send([ANA], {"n": 1}, idempotency_id=uuid4(), conn=conn).created == 0
    assert rows(conn, "SELECT status FROM deliveries ORDER BY id") == [("failed",), ("sent",)]
