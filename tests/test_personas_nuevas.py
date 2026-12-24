"""Agregar a una persona real desde el simulador y avisarle."""
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

import pytest

from ayuda import rows
from central import repository
from ejemplo import directorio, simulador
from ejemplo.directorio import PEOPLE, register


@pytest.fixture(autouse=True)
def same_directory():
    before, names = dict(PEOPLE), dict(simulador.Handler.people)
    yield
    for current, old in ((PEOPLE, before), (simulador.Handler.people, names)):
        current.clear()
        current.update(old)


@pytest.fixture
def site(conn):
    server = ThreadingHTTPServer(("127.0.0.1", 0), simulador.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(**form):
        return urlopen(f"http://127.0.0.1:{server.server_port}/enviar", urlencode(form).encode())

    yield post
    server.shutdown()
    server.server_close()


def test_se_agrega_a_la_empresa_y_recibe_su_aviso(conn, work, site):
    page = site(register="1", company="2", team="seguridad", name="Jorge <b>", email="jorge@correo.cl",
                phone="+56 9 1234 5678").read().decode()
    assert "Jorge &lt;b&gt;" in page and "+56912345678" in page and page.count(" checked") == 1
    [(id_, company)] = rows(conn, "SELECT id, company_id FROM people")
    assert company == 2
    site(company="2", team="seguridad", person=id_, text="Santiago", idempotency_id=uuid4())
    work()
    [sent] = repository.history(conn, 2, status="sent")
    assert (sent["recipient_id"], sent["channel"], sent["address"]) == (id_, "email", "jorge@correo.cl")


def test_sigue_ahi_despues_de_reiniciar(conn):
    person = register(conn, 3, "Jorge", "", "", "U99")
    del PEOPLE[person.id]
    directorio.load(conn)
    assert PEOPLE[person.id] == person and person.addresses == {"slack": "U99"}


@pytest.mark.parametrize("name, email, phone", [
    ("", "a@b.cl", ""), ("Jorge", "", ""), ("Jorge", "sin-arroba", ""), ("Jorge", "", "12"), ("J" * 41, "a@b.cl", ""),
])
def test_datos_incorrectos_no_se_guardan(conn, name, email, phone):
    with pytest.raises(ValueError):
        register(conn, 1, name, email, phone, "")
    assert rows(conn, "SELECT count(*) FROM people") == [(0,)]


def test_no_se_le_puede_escribir_desde_otra_empresa(conn, site):
    person = register(conn, 2, "Jorge", "jorge@correo.cl", "", "")
    with pytest.raises(HTTPError, match="400"):
        site(company="1", team="seguridad", person=person.id, text="Santiago", idempotency_id=uuid4())
