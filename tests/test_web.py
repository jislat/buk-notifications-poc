"""Historial en el navegador."""
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from ayuda import ANA, PEDRO, YEAR, definition
from central import web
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
    BirthNotification.send([ANA], YEAR, conn=conn)
    work()
    BirthNotification.send([PEDRO], YEAR, conn=conn)
    assert "ana@example.com" in get("/") and "pedro@example.com" in get("/")
    assert "pedro@example.com" not in get("/?company=1&recipient=1&status=")
    assert "ana@example.com" not in get("/?status=pending")
    assert "No hay envíos" in get("/?company=2")


def test_escapa_el_contenido(conn, get):
    definition(title="<script>x</script>", body="&").send([ANA], conn=conn)
    page = get("/")
    assert "<script>" not in page and "&lt;script&gt;" in page


@pytest.mark.parametrize("path, options, code", [
    ("/?company=abc", {}, 400), ("/?status=otro", {}, 400), ("/otra", {}, 404),
    ("/", {"method": "POST", "data": b""}, 501),  # solo lectura
])
def test_rechaza_lo_que_no_corresponde(get, path, options, code):
    with pytest.raises(urllib.error.HTTPError) as error:
        get(path, **options)
    assert error.value.code == code
