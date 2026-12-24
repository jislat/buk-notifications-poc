"""Lo que anuncia el simulador es lo que después hace el worker."""
from itertools import chain, combinations
from uuid import uuid4

import pytest

from ayuda import rows
from central import config, repository
from ejemplo.canales import CHANNELS
from ejemplo.casos import send_as_team
from ejemplo.directorio import PEOPLE, ana, camila, pedro
from ejemplo.recorrido import forecast
from ejemplo.simulador import TEAMS, render_simulator, used_today

OFF = [set(some) for some in chain.from_iterable(combinations(CHANNELS, size) for size in range(5))]


@pytest.mark.parametrize("team", TEAMS)
def test_anuncia_el_canal_por_el_que_llega(conn, work, monkeypatch, team):
    monkeypatch.setattr(config, "RETRY_BASE_SECONDS", 0)
    for disabled in OFF:
        conn.execute("TRUNCATE notification_requests CASCADE")
        for channel in CHANNELS:
            repository.set_channel(conn, channel, channel not in disabled)
        for person in PEOPLE.values():
            send_as_team(team, [person], "2026", form_id=uuid4())
        while work():
            conn.execute("UPDATE deliveries SET next_attempt_at = now()")
        sent = rows(conn, """SELECT n.recipient_id, d.channel FROM deliveries d
                             JOIN notifications n ON n.id = d.notification_id WHERE d.status = 'sent'""")
        for person in PEOPLE.values():
            real = {channel for id_, channel in sent if id_ == person.id}
            assert set(forecast(TEAMS[team][2], person, disabled).arrives) == real, (person.first_name, disabled)


def test_explica_por_que_no_llega():
    sin_respaldo = forecast("celebration", ana, {"email"})
    assert (sin_respaldo.verdict, sin_respaldo.steps[0].note) == ("No le llega", "apagado")
    assert forecast("security", ana, {"email"}).verdict == "Le llega por WhatsApp"
    assert [step.note for step in forecast("security", pedro, {"email"}).steps] == [
        "apagado", "sin dirección", "sin dirección"]


def test_anuncia_el_limite_diario(conn, work):
    repository.set_daily_limit(conn, 4, 1)
    send_as_team("personas", [camila], "2026")
    work()
    used = used_today(conn, 4)
    assert used == {camila.id: 1}
    assert "ya recibió 1 de 1" in forecast("survey", camila, set(), used[camila.id], 1).verdict
    assert forecast("security", camila, set(), used[camila.id], 1).arrives == ["email"]
    assert "ya recibió 1 de 1" in render_simulator(set(), {}, 4, "clima", used)
