"""Cada caso del simulador termina como dice la página."""
import pytest

from ayuda import rows
from central import config, repository
from ejemplo import simulador
from ejemplo.casos import CASES, run_case, send_as_team
from ejemplo.directorio import ana, pedro

EXPECTED = {
    "repetida": {"sent": 2}, "simultaneas": {"sent": 2}, "proveedor": {"failed": 1},
    "invalido": {"failed": 1, "sent": 1}, "sin-correo": {"skipped": 1, "sent": 1},
    "faltan-datos": {}, "revertir": {}, "canal": {"skipped": 2},
    "urgente": {"sent": 301}, "worker": {"sent": 1},
}


@pytest.mark.parametrize("key", CASES)
def test_caso_termina_como_promete(conn, work, monkeypatch, key):
    monkeypatch.setattr(config, "RETRY_BASE_SECONDS", 0)
    repository.set_channel(conn, "email", False)  # como queda tras el caso "canal"
    result = run_case(key)
    conn.execute("UPDATE deliveries SET locked_until = now() - interval '1 second'")  # vence el plazo
    while work():
        pass
    assert dict(rows(conn, "SELECT status, count(*) FROM deliveries GROUP BY 1")) == EXPECTED[key]
    page = simulador.render_result(conn, result)
    assert "Actualizando" not in page
    assert result.expected in page


def test_el_aviso_critico_sale_en_el_primer_lote(conn, work):
    result = run_case("urgente")
    work()
    assert rows(conn, "SELECT status FROM deliveries WHERE priority = 1") == [("sent",)]
    assert rows(conn, "SELECT count(*) FROM deliveries WHERE status = 'pending'") == [(201,)]
    assert "Actualizando" in simulador.render_result(conn, result)


@pytest.mark.parametrize("team, text", [("personas", "2026"), ("clima", "Clima"), ("seguridad", "Lima")])
def test_cada_equipo_envia(conn, work, team, text):
    result = send_as_team(team, [ana, pedro], text)
    work()
    sent = repository.history(conn, 1, status="sent", request_ids=result.request_ids)
    assert {row["source"] for row in sent} == {team} and len(sent) == 2
