"""Historial en el navegador."""
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from urllib.parse import quote
from uuid import uuid4

import pytest

from ayuda import ANA, PEDRO, YEAR, definition
from central import Recipient, web
from ejemplo.personas import BirthNotification


@pytest.fixture
def get(conn):
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(path, **options):
        url = f"http://127.0.0.1:{server.server_port}{path}"
        with urllib.request.urlopen(urllib.request.Request(url, **options)) as response:
            return response.read().decode()

    yield request
    server.shutdown()
    server.server_close()


def test_filtra_por_empresa_persona_y_estado(conn, work, get):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    work()
    BirthNotification.send([PEDRO], YEAR, conn=conn, idempotency_id=uuid4())
    assert "ana@example.com" in get("/") and "pedro@example.com" in get("/")
    assert "pedro@example.com" not in get("/?company=1&person=1&status=")
    assert "ana@example.com" not in get("/?status=pending")
    assert "aún no tiene envíos" in get("/?company=2")


def test_escapa_el_contenido(conn, get):
    definition(title="<script>x</script>", body="&").send([ANA], conn=conn, idempotency_id=uuid4())
    page = get("/")
    assert "<script>x" not in page and "&lt;script&gt;x" in page


@pytest.mark.parametrize("person, found", [
    ("ana", True), ("ANA@EXAMPLE", True), ("%", False), ("pedro", False), ("1", True), ("99", False), ("", True),
])
def test_busca_a_la_persona_por_texto(conn, get, person, found):
    BirthNotification.send([ANA], YEAR, conn=conn, idempotency_id=uuid4())
    assert ("ana@example.com" in get("/?person=" + quote(person))) is found


def test_encuentra_por_nombre_sin_tildes_y_aunque_no_tenga_direccion(conn, get, monkeypatch):
    monkeypatch.setattr(web.Handler, "people", {9: "Sofía"})
    BirthNotification.send([ANA, Recipient(9, 1, "Sofía")], YEAR, conn=conn, idempotency_id=uuid4())
    page = get("/?person=sofia")
    assert "sin dirección" in page and "ana@example.com" not in page


def test_solo_corre_el_codigo_de_la_pagina(conn, get):
    page = get("/")
    code = page.split('<script type="module">')[1].split("</script>")[0]
    assert web.script_hash(code) in web.Handler.scripts


@pytest.mark.parametrize("path, options, code", [
    ("/?company=abc", {}, 400), ("/?status=otro", {}, 400), ("/otra", {}, 404),
    ("/", {"method": "POST", "data": b""}, 501),  # solo lectura
])
def test_rechaza_lo_que_no_corresponde(get, path, options, code):
    with pytest.raises(urllib.error.HTTPError) as error:
        get(path, **options)
    assert error.value.code == code


def test_entrega_solo_las_tipografias_que_existen(get, monkeypatch):
    monkeypatch.setitem(web.FONTS, "/fonts/prueba.woff2", b"abc")
    assert get("/fonts/prueba.woff2") == "abc"
    with pytest.raises(urllib.error.HTTPError):
        get("/fonts/../web.py")
