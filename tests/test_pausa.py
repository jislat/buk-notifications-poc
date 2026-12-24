"""El proveedor rechaza la clave: el canal se pausa y no se pierde nada."""
import io
import urllib.error
from uuid import uuid4

import pytest

from ayuda import YEAR, definition, rows
from central import Recipient, config, repository
from central.channels.email import EmailChannel
from central.models import Content, Message
from ejemplo.personas import BirthNotification

JORGE = Recipient(1, 1, "Jorge", {"email": "jorge@correo.cl", "whatsapp": "w"})


@pytest.fixture
def key(monkeypatch):
    """SendGrid de mentira: responde según key["code"]."""
    state = {"code": 401}

    def urlopen(request, timeout):
        if state["code"] >= 400:
            raise urllib.error.HTTPError(request.full_url, state["code"], "", None, io.BytesIO(b"no"))
        response = io.BytesIO()
        response.headers = {"X-Message-Id": "abc"}
        return response

    monkeypatch.setattr(config, "EMAIL_PROVIDER", "sendgrid")
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return state


def test_espera_sin_gastar_intentos_y_sale_al_corregir_la_clave(conn, work, key):
    BirthNotification.send([JORGE], YEAR, conn=conn, idempotency_id=uuid4())
    for _ in range(config.MAX_ATTEMPTS + 2):
        assert work() == 1
        assert work() == 0  # en pausa: nadie insiste
        conn.execute("UPDATE channels SET paused_until = now()")
    assert rows(conn, "SELECT status, attempts FROM deliveries") == [("pending", 0)]
    key["code"] = 202
    work()
    assert rows(conn, "SELECT status, provider_message_id FROM deliveries") == [("sent", "abc")]


def test_lo_critico_sale_por_su_respaldo(conn, work, key):
    definition(category="security").send([JORGE], conn=conn, idempotency_id=uuid4())
    work()
    work()
    assert rows(conn, "SELECT channel, status FROM deliveries ORDER BY id") == [
        ("email", "failed"), ("whatsapp", "sent")
    ]


@pytest.mark.parametrize("code, retryable, channel_down", [
    (400, False, False), (401, False, True), (403, False, True), (429, True, False), (503, True, False),
])
def test_clasifica_los_errores_de_sendgrid(key, code, retryable, channel_down):
    key["code"] = code
    result = EmailChannel().send(Message(1, "jorge@correo.cl", Content("t", "b")))
    assert (result.ok, result.retryable, result.channel_down) == (False, retryable, channel_down)
