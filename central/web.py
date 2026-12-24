"""Historial en el navegador. Solo lectura, con la misma consulta de auditoría.

No tiene inicio de sesión: en el monolito usaría el suyo, y la empresa saldría
de la sesión en vez del formulario.
"""
import base64
import hashlib
import logging
import unicodedata
from collections.abc import Mapping
from datetime import timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import parse_qs, urlsplit

import psycopg

from . import repository

log = logging.getLogger("central.web")
PAGE = Template((Path(__file__).parent / "web.html").read_text(encoding="utf-8"))
STYLE = (Path(__file__).parent / "web.css").read_text(encoding="utf-8")
SCRIPT = (Path(__file__).parent / "web.js").read_text(encoding="utf-8")
FONTS = {f"/fonts/{path.name}": path.read_bytes() for path in (Path(__file__).parent / "fonts").glob("*.woff2")}

STATUSES = {
    "standby": "En reserva",
    "unused": "No requerido",
    "pending": "Pendiente",
    "processing": "Enviando",
    "sent": "Enviado",
    "delivered": "Entregado",
    "bounced": "Rebotado",
    "failed": "Fallido",
    "skipped": "Omitido",
    "no_address": "Sin dirección",
}
EVENTS = {
    **STATUSES,
    "queued": "En cola",
    "activated": "Se activa como respaldo",
    "repeated": "Intento rechazado por repetido:",
    "held": "Canal en pausa, vuelve a la cola",
    "retry_scheduled": "Error temporal, se reintentará",
}


def script_hash(script: str) -> str:
    """El navegador solo ejecuta el código con esta huella: un texto inyectado no corre."""
    return "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"


def plain(text: str) -> str:
    """Sin tildes ni mayúsculas, para que "sofia" encuentre a Sofía."""
    letters = unicodedata.normalize("NFD", text.casefold())
    return "".join(letter for letter in letters if not unicodedata.combining(letter))


def render_row(row: Mapping[str, Any], people: Mapping[int, str] | None = None) -> str:
    """Todo dato se escapa: el contenido viene de otros equipos y de usuarios."""
    text = {key: escape(str(value)) for key, value in row.items() if value is not None}
    created = row["created_at"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
    reason = " · ".join(text[key] for key in ("status_reason", "last_error") if key in text)
    receipt = f"<p>Id del proveedor: {text['provider_message_id']}</p>" if "provider_message_id" in text else ""
    events = "".join(
        f"<li><time>{escape(event['at'])}</time> "
        f"<b>{escape(EVENTS.get(event['event'], event['event']))}</b> "
        f"{escape(event['detail'] or '')}</li>"
        for event in row["events"] or []
    )
    rejected = [event["detail"] or "" for event in row["events"] or [] if event["event"] == "repeated"]
    repeats = "" if not rejected else (
        f'<small class="rejected">✕ {len(rejected)} intento{"" if len(rejected) == 1 else "s"} más, '
        f'no enviado{"" if len(rejected) == 1 else "s"}: {escape(rejected[-1].split(",")[0])}</small>')
    person = escape((people or {}).get(row["recipient_id"], f"Persona {row['recipient_id']}"))
    status, name = ("scheduled", "Programado") if row["scheduled"] else (row["status"], STATUSES[row["status"]])
    if row["scheduled"]:
        due = row["next_attempt_at"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        events += f"<li><time>{due}</time> <b>Sale en esta fecha</b></li>"
    return f"""<details data-id="{row['delivery_id']}">
  <summary>
    <time>{created}</time>
    <span class="who">{person}<small>{text.get('address', 'sin dirección')}</small></span>
    <span class="what">{escape(row['payload']['title'])}<small>{text['type_key']} por {text['channel']}</small>{repeats}</span>
    <span class="status {status}">{name}</span>
  </summary>
  <div class="detail">
    <section><h3>Contenido</h3><p>{escape(row['payload']['body'])}</p></section>
    <section><h3>Origen</h3><p>{text.get('source', '-')}, por {text.get('triggered_by', '-')}</p></section>
    <section><h3>Recorrido</h3><ol>{events}</ol>
      <p>Intentos: {row['attempts']}{f' · {reason}' if reason else ''}</p>{receipt}</section>
  </div>
</details>"""


def render_page(
    rows: list[dict[str, Any]], company_id: int, person: str, status: str | None,
    nav: str = "", companies: Mapping[int, str] | None = None, people: Mapping[int, str] | None = None,
    start: str = "",
) -> str:
    """`start` se muestra cuando la empresa aún no tiene envíos."""
    empty = f'<div class="empty">{start}</div>' if start and not person and not status else (
        '<p class="empty">No hay envíos con estos filtros.</p>')
    if companies:
        chosen = "".join(
            f'<option value="{key}"{" selected" if key == company_id else ""}>{escape(name)}</option>'
            for key, name in companies.items()
        )
        company = f'<select name="company">{chosen}</select>'
    else:
        company = f'<input name="company" type="number" min="1" required value="{company_id}">'
    options = "".join(
        f'<option value="{key}"{" selected" if key == status else ""}>{name}</option>'
        for key, name in STATUSES.items()
    )
    return PAGE.substitute(
        style=STYLE,
        nav=nav,
        company=company,
        person=escape(person),
        script=SCRIPT,
        options=options,
        count=f"{len(rows)} envío{'' if len(rows) == 1 else 's'}" + (" (los más recientes)" if len(rows) == 100 else ""),
        rows="\n".join(render_row(row, people=people) for row in rows) or empty,
    )


class Handler(BaseHTTPRequestHandler):
    # La central solo conoce ids y direcciones. Quien la extienda puede agregar nombres y enlaces
    nav = ""
    companies: Mapping[int, str] = {}
    people: Mapping[int, str] = {}
    scripts = script_hash(SCRIPT)

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path in FONTS:
            return self.respond(200, FONTS[url.path], "font/woff2")
        if url.path != "/":
            return self.respond(404, "No existe")
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        try:
            company_id = int(query.get("company", "1"))
        except ValueError:
            return self.respond(400, "La empresa debe ser un número")
        if self.companies and company_id not in self.companies:
            return self.respond(400, "Empresa desconocida")
        status = query.get("status")
        if status and status not in STATUSES:
            return self.respond(400, "Estado desconocido")
        person = query.get("person", "").replace("\0", "").strip()[:100]
        with repository.connect() as conn:
            rows = self.search(conn, company_id, person, status)
        self.respond(200, render_page(
            rows, company_id, person, status, self.nav, self.companies, self.people, self.start(company_id)
        ))

    def start(self, company_id: int) -> str:
        """Qué mostrar si la empresa aún no tiene envíos."""
        return "<p>Esta empresa aún no tiene envíos.</p>"

    def search(
        self, conn: psycopg.Connection, company_id: int, person: str, status: str | None
    ) -> list[dict[str, Any]]:
        """Un número es el id de la persona; un texto, parte de su nombre o de una dirección."""
        if person.isascii() and person.isdigit() and len(person) < 19:
            return repository.history(conn, company_id, int(person), status)
        named = [id_ for id_, name in self.people.items() if plain(person) in plain(name)] if person else []
        return repository.history(conn, company_id, status=status, search=person or None, named=named)

    def respond(self, code: int, body: str | bytes, kind: str = "text/html; charset=utf-8") -> None:
        content = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        if kind.startswith("font"):
            self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; "
                         f"connect-src 'self'; script-src {self.scripts}")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: Any) -> None:
        log.info(format, *args)


def run(host: str, port: int) -> None:
    log.info("Historial en http://localhost:%d", port)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
