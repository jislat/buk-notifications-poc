"""La central reconoce sola un aviso repetido, y envíos con fecha y hora."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ayuda import ANA, definition, rows
from central import repository


def test_mismos_datos_el_mismo_dia_es_un_solo_aviso(conn):
    notification = definition()

    def created(data):
        return notification.send([ANA], data, conn=conn).created

    assert created({"days": 5, "type": "legal"}) == 1
    assert created({"type": "legal", "days": 5}) == 0  # en otro orden
    assert created({"days": 6, "type": "legal"}) == 1
    conn.execute("UPDATE notifications SET event_day = event_day - 1")
    assert created({"days": 5, "type": "legal"}) == 1  # otro día


def test_la_repeticion_queda_en_el_historial(conn, work):
    notification = definition(category="general")
    notification.send([ANA], conn=conn)
    work()
    notification.send([ANA], source="api", conn=conn)
    [row] = repository.history(conn, 1, 1)
    last = row["events"][-1]
    assert (last["event"], last["detail"]) == ("repeated", "mismos datos el mismo día, la pidió api")


def test_llamadas_a_la_vez_dejan_pasar_una(conn):
    notification = definition()
    with ThreadPoolExecutor(20) as threads:
        created = [s.created for s in threads.map(
            lambda _: notification.send([ANA], {"course": "Excel"}), range(40))]
    assert sum(created) == 1


def test_sale_recien_en_su_fecha(conn, work):
    send_at = datetime.now(timezone.utc) + timedelta(hours=1)
    definition(category="general").send([ANA], send_at=send_at, conn=conn)
    assert work() == 0
    [row] = repository.history(conn, 1, 1)
    assert row["scheduled"] and row["next_attempt_at"] == send_at
    conn.execute("UPDATE deliveries SET next_attempt_at = now()")
    work()
    assert rows(conn, "SELECT status FROM deliveries") == [("sent",)]


def test_la_fecha_necesita_zona_horaria(conn):
    with pytest.raises(ValueError, match="zona horaria"):
        definition().send([ANA], send_at=datetime(2027, 1, 1, 9), conn=conn)


def test_programado_a_otra_hora_no_es_repetido(conn):
    notification = definition()
    morning = datetime(2027, 1, 4, 9, tzinfo=ZoneInfo("America/Santiago"))
    hours = [morning, morning, morning.astimezone(timezone.utc), morning.replace(hour=18)]
    assert [notification.send([ANA], send_at=at, conn=conn).created for at in hours] == [1, 0, 0, 1]


def test_unique_by_ignora_los_datos_que_cambian(conn):
    notification = definition(unique_by=("login_id",))

    def created(login_id, time):
        return notification.send([ANA], {"login_id": login_id, "time": time}, conn=conn).created

    assert created("a1", "09:00:01") == 1
    assert created("a1", "09:00:07") == 0  # mismo hecho, otra hora
    assert created("a2", "09:00:07") == 1


def test_unique_by_no_vence(conn):
    notification = definition(category="general", unique_by=("login_id",))
    notification.send([ANA], {"login_id": "a1"}, conn=conn)
    conn.execute("UPDATE notifications SET created_at = created_at - interval '1 year'")
    later = datetime.now(timezone.utc) + timedelta(days=30)
    assert notification.send([ANA], {"login_id": "a1"}, conn=conn).created == 0
    assert notification.send([ANA], {"login_id": "a1"}, send_at=later, conn=conn).created == 0
    repository.create_schema(conn)  # volver a levantar no cambia la regla
    assert notification.send([ANA], {"login_id": "a1"}, source="api", conn=conn).created == 0
    [row] = repository.history(conn, 1, 1)
    assert row["events"][-1]["detail"] == "mismo id, la pidió api"


def test_unique_by_a_la_vez_deja_pasar_una(conn):
    notification = definition(unique_by=("login_id",))
    with ThreadPoolExecutor(20) as threads:
        created = [s.created for s in threads.map(
            lambda n: notification.send([ANA], {"login_id": "a1", "time": n}), range(40))]
    assert sum(created) == 1


@pytest.mark.parametrize("data", [{}, {"login_id": None}, {"login_id": ""}])
def test_unique_by_sin_valor_no_guarda_nada(conn, data):
    with pytest.raises(ValueError, match="unique_by"):
        definition(unique_by=("login_id",)).send([ANA], data, conn=conn)
    assert rows(conn, "SELECT count(*) FROM notification_requests") == [(0,)]
