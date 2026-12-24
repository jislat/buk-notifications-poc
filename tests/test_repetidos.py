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
