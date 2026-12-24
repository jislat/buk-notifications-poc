"""Cada caso del simulador termina como dice la página."""
from dataclasses import replace
from uuid import uuid4

import pytest

from ayuda import rows
from central import config, repository, web
from central.channels.email import EmailChannel
from central.models import SendResult
from ejemplo import simulador
from ejemplo.casos import CASES, REAL_CASES, run_case, send_as_team, send_real
from ejemplo.directorio import ana, pedro

EXPECTED = {
    "programado": {"sent": 1},
    "clave": {"sent": 1},
    "spam": {"sent": 6}, "antispam": {"sent": 4, "skipped": 2},
    "repetida": {"sent": 2, "unused": 2}, "simultaneas": {"sent": 2, "unused": 2}, "proveedor": {"failed": 1},
    "invalido": {"failed": 1, "sent": 1, "unused": 2},
    "sin-correo": {"no_address": 1, "sent": 1, "unused": 2},
    "faltan-datos": {}, "revertir": {}, "canales": {"sent": 4},
    "canal": {"skipped": 2, "sent": 1, "unused": 1}, "jerarquia": {"skipped": 2, "sent": 1},
    "rechazo": {"failed": 1, "sent": 1, "unused": 1}, "solo-sms": {"no_address": 1, "sent": 1},
    "urgente": {"sent": 301}, "worker": {"sent": 1, "unused": 2},
}


@pytest.mark.parametrize("key", CASES)
def test_caso_termina_como_promete(conn, work, monkeypatch, key):
    monkeypatch.setattr(config, "RETRY_BASE_SECONDS", 0)
    repository.set_channel(conn, "email", False)  # como queda tras el caso "canal"
    result = run_case(key)
    conn.execute("UPDATE deliveries SET locked_until = now() - interval '1 second'")  # vence el plazo
    conn.execute("UPDATE channels SET paused_until = now()")  # termina la pausa
    conn.execute("UPDATE deliveries SET next_attempt_at = now()")  # llega la hora
    while work():
        pass
    assert dict(rows(conn, """SELECT status, count(*) FROM deliveries d JOIN notifications n
                             ON n.id = d.notification_id GROUP BY 1""")) == EXPECTED[key]
    page = simulador.render_result(conn, result)
    assert "<script" not in page  # ya no se actualiza
    assert result.expected in page


def test_el_aviso_critico_sale_en_el_primer_lote(conn, work):
    result = run_case("urgente")
    work()
    assert rows(conn, "SELECT status FROM deliveries WHERE priority = 1") == [("sent",)]
    assert rows(conn, "SELECT count(*) FROM deliveries WHERE status = 'pending'") == [(201,)]
    assert "<script" in simulador.render_result(conn, result)


@pytest.mark.parametrize("team, text, count", [
    ("personas", "2026", 2), ("clima", "Clima", 4), ("seguridad", "Lima", 2),
])
def test_cada_equipo_envia(conn, work, team, text, count):
    result = send_as_team(team, [ana, pedro], text)
    work()
    sent = repository.history(conn, 1, status="sent", request_ids=result.request_ids)
    assert {row["source"] for row in sent} == {team} and len(sent) == count


def test_cada_empresa_ve_solo_sus_envios(conn, work):
    """La misma persona y año en dos empresas son dos avisos distintos."""
    for company in (1, 2):
        send_as_team("personas", [replace(ana, company_id=company)], "2026")
    assert len(repository.history(conn, 1)) == len(repository.history(conn, 2)) == 1
    page = web.render_page([], 2, "", None, companies=simulador.COMPANIES)
    assert '<option value="2" selected>Transportes Cóndor</option>' in page


@pytest.mark.parametrize("key", REAL_CASES)
def test_de_dos_llamadas_a_la_vez_sale_un_solo_correo_real(conn, work, monkeypatch, key):
    sent = []

    def sendgrid(self, email):
        sent.append(email["personalizations"][0]["to"][0]["email"])
        return SendResult(ok=True)

    monkeypatch.setattr(config, "EMAIL_PROVIDER", "sendgrid")
    monkeypatch.setattr(EmailChannel, "_sendgrid", sendgrid)
    result = send_real(key, "yo@correo.cl")
    simulated = send_as_team("personas", [ana], "2026")  # @example.com nunca sale de verdad
    while work():
        pass
    assert sent == ["yo@correo.cl"]
    assert "✓ Enviado por SendGrid" in simulador.render_result(conn, result)
    assert "✓ Enviado (simulado)" in simulador.render_result(conn, simulated)


def test_rechaza_un_correo_mal_escrito():
    with pytest.raises(ValueError, match="no es válido"):
        send_real("uno", "sin-arroba")


def test_el_panel_muestra_cada_etapa(conn, work):
    def phase():
        return simulador.render_result(conn, result).split('data-phase="')[1].split('"')[0]

    result = send_as_team("seguridad", [ana], "Lima")
    assert phase() == "queued"
    [delivery] = repository.claim(conn, 1)
    assert phase() == "sending"
    repository.finish(conn, delivery, "pending", detail="HTTP 503")
    assert phase() == "retry"
    work()
    assert phase() == "done"


def test_solo_muestra_las_personas_de_la_empresa():
    page = simulador.render_simulator(set(), {}, company=2)
    assert "Elena" in page and "Tomás" in page
    assert "Ana" not in page.split("<h2>Correo real</h2>")[0]


def test_el_historial_vacio_lleva_al_simulador_de_esa_empresa():
    page = web.render_page([], 2, "", None, start=simulador.Handler.start(None, 2))
    assert 'href="/enviar?company=2"' in page
    filtered = web.render_page([], 2, "ana", None, start=simulador.Handler.start(None, 2))
    assert "No hay envíos con estos filtros" in filtered and "/enviar?company=2" not in filtered


def test_el_resumen_distingue_personas_de_envios():
    assert simulador.summary(2, {"email": 2, "slack": 2}) == "2 personas · 4 envíos: 2 por correo y 2 por Slack"
    assert simulador.summary(1, {"email": 1}) == "1 persona · 1 envío: 1 por correo"


@pytest.mark.parametrize("key", simulador.SHOWN_CASES)
def test_cada_caso_visible_dice_la_empresa_que_usa(conn, key):
    assert run_case(key).company_id == simulador.SHOWN_CASES[key]


def test_repetir_un_envio_dice_por_que_se_rechazo(conn):
    form = uuid4()
    first = send_as_team("personas", [ana], "2026", form_id=form)
    same_id = send_as_team("personas", [ana], "2027", form_id=form)
    assert "Rechazado: mismo id de idempotencia" in simulador.render_result(conn, same_id)
    same_data = send_as_team("personas", [ana], "2026")
    assert "Rechazado: mismos datos el mismo día" in simulador.render_result(conn, same_data)
    page = simulador.render_result(conn, first)  # el original muestra los intentos, sin abrirlo
    assert "✕ 2 intentos más, no enviados" in page.split('<div class="detail">')[0]
    assert "Rechazado" not in simulador.render_result(conn, send_as_team("personas", [ana], "2028"))


def test_muestra_los_datos_registrados_de_cada_persona():
    page = simulador.render_simulator(set(), {}, company=1, team="seguridad")
    assert "<b>Correo</b> ana@example.com" in page and "<b>WhatsApp</b> +56900000001" in page
    assert "Sin datos de contacto" in page  # Sofía
    assert "Si no se puede, por <b>WhatsApp</b> y después por <b>SMS</b>." in page
