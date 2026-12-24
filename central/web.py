"""Historial en el navegador. Solo lectura, con la misma consulta de auditoría.

No tiene inicio de sesión: en el monolito usaría el suyo, y la empresa saldría
de la sesión en vez del formulario.
"""
import logging
from collections.abc import Mapping
from datetime import timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import repository

log = logging.getLogger("central.web")
PAGE = Template((Path(__file__).parent / "web.html").read_text(encoding="utf-8"))
STYLE = (Path(__file__).parent / "web.css").read_text(encoding="utf-8")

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
    "repeated": "Se pidió de nuevo y no se envió",
    "held": "Canal en pausa, vuelve a la cola",
    "retry_scheduled": "Error temporal, se reintentará",
}


def render_row(row: Mapping[str, Any], opened: bool = False) -> str:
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
    status, name = ("scheduled", "Programado") if row["scheduled"] else (row["status"], STATUSES[row["status"]])
    if row["scheduled"]:
        due = row["next_attempt_at"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        events += f"<li><time>{due}</time> <b>Sale en esta fecha</b></li>"
    return f"""<details{' open' if opened else ''}>
  <summary>
    <time>{created}</time>
    <span class="who">Persona {text['recipient_id']}<small>{text.get('address', 'sin dirección')}</small></span>
    <span class="what">{escape(row['payload']['title'])}<small>{text['type_key']} por {text['channel']}</small></span>
    <span class="status {status}">{name}</span>
  </summary>
  <div class="detail">
    <section><h3>Contenido</h3><p>{escape(row['payload']['body'])}</p></section>
    <section><h3>Origen</h3><p>{text.get('source', '-')}, por {text.get('triggered_by', '-')}</p>
      <h3>Tema</h3><p>{text['event_key'] or 'sin datos'}</p></section>
    <section><h3>Recorrido</h3><ol>{events}</ol>
      <p>Intentos: {row['attempts']}{f' · {reason}' if reason else ''}</p>{receipt}</section>
  </div>
</details>"""


def render_page(
    rows: list[dict[str, Any]], company_id: int, recipient_id: int | None, status: str | None,
    nav: str = "", companies: Mapping[int, str] | None = None,
) -> str:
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
        recipient="" if recipient_id is None else recipient_id,
        options=options,
        count=f"{len(rows)} envíos" + (" (los más recientes)" if len(rows) == 100 else ""),
        rows="\n".join(map(render_row, rows)) or '<p class="empty">No hay envíos con estos filtros.</p>',
    )


class Handler(BaseHTTPRequestHandler):
    # La central solo conoce ids. Quien la extienda puede agregar nombres y enlaces
    nav = ""
    companies: Mapping[int, str] = {}
    csp = "default-src 'none'; style-src 'unsafe-inline'"

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path != "/":
            return self.respond(404, "No existe")
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        try:
            company_id = int(query.get("company", "1"))
            recipient_id = int(query["recipient"]) if "recipient" in query else None
        except ValueError:
            return self.respond(400, "Empresa y persona deben ser números")
        if self.companies and company_id not in self.companies:
            return self.respond(400, "Empresa desconocida")
        status = query.get("status")
        if status and status not in STATUSES:
            return self.respond(400, "Estado desconocido")
        with repository.connect() as conn:
            rows = repository.history(conn, company_id, recipient_id, status)
        self.respond(200, render_page(
            rows, company_id, recipient_id, status, self.nav, self.companies
        ))

    def respond(self, code: int, body: str) -> None:
        content = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Content-Security-Policy", self.csp)
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: Any) -> None:
        log.info(format, *args)


def run(host: str, port: int) -> None:
    log.info("Historial en http://localhost:%d", port)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
