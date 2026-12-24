"""Simulador en el navegador: python -m ejemplo.simulador

Agrega al historial una página para enviar como cada equipo y provocar casos
borde. Es solo para la demo: no forma parte de la central.
"""
import argparse
import logging
import uuid
from collections.abc import Mapping
from html import escape
from http.server import ThreadingHTTPServer
from pathlib import Path
from datetime import datetime
from string import Template
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import psycopg

from central import Recipient, config, repository, web
from central.channels.email import TEST_DOMAIN

from . import clima, personas, recorrido, seguridad
from .casos import CASES, REAL_CASES, Result, run_case, send_as_team, send_real
from .directorio import COMPANIES, COMPANY, LIMITS, PEOPLE

PAGE = Template((Path(__file__).parent / "simulador.html").read_text(encoding="utf-8"))


def top(current: str) -> str:
    """Barra superior, con la página actual marcada."""
    links = "".join(
        f'<a href="{path}"{" aria-current=page" if path == current else ""}>{name}</a>'
        for path, name in (("/enviar", "Simulador"), ("/", "Historial"))
    )
    return f'<nav class="top"><b>Central de notificaciones <span>PoC</span></b>{links}</nav>'


# Sin JavaScript, la página se recarga sola
SCRIPT = (Path(__file__).parent / "simulador.js").read_text(encoding="utf-8")
LIVE = (
    '<noscript><meta http-equiv="refresh" content="2"></noscript>'
    f'<script type="module">{SCRIPT}</script>'
)
# Casos visibles y la empresa que usa cada uno. Los demás de CASES se prueban en tests/
SHOWN_CASES = {"antispam": 3, "proveedor": COMPANY, "jerarquia": COMPANY}
SHOWN = 8  # envíos que se listan en el resultado

TEAMS = {  # nombre, qué avisa, categoría, y el dato que se puede cambiar
    "personas": ("Personas", "Feliz cumpleaños", personas.BirthNotification.category, "Año", "number", "2026"),
    "clima": ("Clima", "Invitación a una encuesta", clima.SurveyNotification.category,
              "Nombre de la encuesta", "text", "Clima 2026"),
    "seguridad": ("Seguridad", "Alerta de inicio de sesión", seguridad.LoginNotification.category,
                  "Ciudad", "text", "Santiago"),
}
CHANNEL_NAMES = recorrido.NAMES
SEND_AT = (
    '<label>Enviar el (opcional, hora de Chile) <input name="send_at" type="datetime-local"></label>'
)

REPEATED = """<section class="progress none" data-phase="none" role="status">
  <strong>No se envió: es un aviso repetido</strong>
  <p>Trae el mismo id que un envío anterior, como al apretar el botón varias veces, o los mismos datos que otro de hoy.
  La central lo ignora y lo anota en el historial del envío original.</p>
  <p>Para crear otro aviso, usa «Volver al simulador», que abre un formulario con un id nuevo, y cambia el año, la
  encuesta o la ciudad.</p>
</section>"""

RESULTS: dict[str, Result] = {}  # en memoria: se pierden al reiniciar, y basta para la demo


def used_today(conn: psycopg.Connection, company: int) -> dict[int, int]:
    """Avisos que ya ocuparon el cupo de hoy, por persona."""
    return dict(conn.execute(
        """SELECT n.recipient_id, count(*) FROM notifications n JOIN company_settings s USING (company_id)
           WHERE n.company_id = %s AND n.counted_at >= date_trunc('day', now(), s.timezone)
           GROUP BY n.recipient_id""", (company,)).fetchall())


def render_person(person: Recipient, forecast: recorrido.Forecast, checked: bool) -> str:
    steps = "".join(
        f'<li class="{step.state}"><b>{CHANNEL_NAMES[step.channel]}</b> {step.note}</li>' for step in forecast.steps
    )
    return f"""<label class="person{'' if forecast.arrives else ' none'}">
  <input type="checkbox" name="person" value="{person.id}"{' checked' if checked else ''}>
  <span class="name">{person.first_name}</span>
  <ol class="path">{steps}</ol>
  <span class="verdict">{forecast.verdict}</span>
</label>"""


def render_simulator(
    disabled: set[str], paused: Mapping[str, str], company: int = COMPANY, team: str = "personas",
    used: Mapping[int, int] | None = None,
) -> str:
    name, what, category, label, kind, value = TEAMS[team]
    companies = "".join(
        f'<a href="/enviar?company={key}&amp;team={team}"{" aria-current=page" if key == company else ""}>{title}</a>'
        for key, title in COMPANIES.items()
    )
    teams = "".join(
        f'<a href="/enviar?company={company}&amp;team={key}"{" aria-current=page" if key == team else ""}>'
        f"<b>{info[0]}</b> {info[1]}</a>"
        for key, info in TEAMS.items()
    )
    switches = "".join(
        f"""<form class="channel" method="post" action="/enviar">
  <input type="hidden" name="channel" value="{key}"><input type="hidden" name="company" value="{company}">
  <input type="hidden" name="team" value="{team}">
  <span class="status {'failed' if key in disabled else 'pending' if key in paused else 'sent'}">{CHANNEL_NAMES[key]} {
      'apagado' if key in disabled else 'en pausa' if key in paused else 'encendido'}</span>
  <button name="state" value="{'on' if key in disabled else 'off'}">{'Encender' if key in disabled else 'Apagar'}</button>
</form>"""
        for key in recorrido.used_channels(category)
    )
    members = [person for person in PEOPLE.values() if person.company_id == company]
    limit = LIMITS.get(company)
    people = "".join(
        render_person(person, recorrido.forecast(category, person, disabled, (used or {}).get(person.id, 0), limit),
                      checked=person in members[:2])
        for person in members
    )
    limit_text = (
        f"Esta empresa permite {limit} aviso{'' if limit == 1 else 's'} al día por persona, sin contar los críticos."
        if limit else "Esta empresa no tiene límite diario."
    )
    content = f"""<h1>Simulador de envíos</h1>
<h2><i>1</i> Elige la empresa</h2><nav class="tabs" aria-label="Empresa">{companies}</nav><p>{limit_text}</p>
<h2><i>2</i> Elige el equipo que avisa</h2><nav class="tabs teams" aria-label="Equipo">{teams}</nav>
<h2><i>3</i> Elige a quién y mira por dónde le llega</h2>
<p>{recorrido.rule(category)} Apaga un canal para ver cómo cambia:</p>
<div class="switches">{switches}</div>
<form class="send" method="post" action="/enviar">
  <input type="hidden" name="team" value="{team}">
  <input type="hidden" name="idempotency_id" value="{uuid.uuid4()}">
  <input type="hidden" name="company" value="{company}">
  <div class="people">{people}</div>
  <h2><i>4</i> Envía</h2>
  <div class="fields"><label>{label} <input name="text" type="{kind}" value="{value}" required maxlength="80"></label>
  {SEND_AT if team == "personas" else ""}
  <button>Enviar como {name}</button></div>
</form>
{render_more()}"""
    return PAGE.substitute(style=web.STYLE, nav=top("/enviar"), title="Simulador", refresh="", content=content)


def render_more() -> str:
    """Pruebas aparte del flujo principal: correo real y casos borde."""
    cases = "".join(
        f"""<form class="card" method="post" action="/enviar">
  <h3>{case.title}</h3><p>{case.expected}</p><small>Usa la empresa {COMPANIES[company_id]}</small>
  <button name="case" value="{key}">Probar</button>
</form>"""
        for key, case, company_id in ((key, CASES[key], used) for key, used in SHOWN_CASES.items())
    )
    provider = (
        "SendGrid está activo: estos correos salen de verdad. Las direcciones @example.com siguen simuladas."
        if config.EMAIL_PROVIDER == "sendgrid" else
        "SendGrid está apagado, así que también se simulan. Para activarlo, completa <code>.env</code> "
        "y ejecuta <code>docker compose up -d</code>."
    )
    real = "".join(
        f'<div><button name="real" value="{key}">{title}</button><small>{expected}</small></div>'
        for key, (title, expected) in REAL_CASES.items()
    )
    return (
        '<details class="more"><summary>Más pruebas: casos borde y correo real</summary>'
        f'<h2>Casos borde</h2><p>Cada botón provoca un problema y muestra cómo responde la central.</p>'
        f'<div class="grid">{cases}</div>'
        f'<h2>Correo real</h2><form class="card" method="post" action="/enviar"><p>{provider}</p>'
        f'<label>Tu correo <input name="address" type="email" required placeholder="tu@correo.com"></label>'
        f'<div class="grid">{real}</div></form></details>'
    )


def render_result(conn: psycopg.Connection, result: Result) -> str:
    states = conn.execute(
        """SELECT d.status, count(*), count(*) FILTER (WHERE d.attempts > 0)
           FROM deliveries d JOIN notifications n ON n.id = d.notification_id
           WHERE n.request_id = ANY(%s) GROUP BY d.status""", (result.request_ids,)
    ).fetchall()
    counts: dict[str, int] = {status: count for status, count, _ in states}
    retrying = any(status == "pending" and tried for status, _, tried in states)
    waiting_on = {key for key, in conn.execute(
        """SELECT d.channel FROM deliveries d JOIN notifications n ON n.id = d.notification_id
           WHERE d.status = 'pending' AND n.request_id = ANY(%s)""", (result.request_ids,)).fetchall()}
    due = conn.execute(
        """SELECT min(d.next_attempt_at) FROM deliveries d JOIN notifications n ON n.id = d.notification_id
           WHERE d.status = 'pending' AND d.attempts = 0 AND n.request_id = ANY(%s)
           HAVING min(d.next_attempt_at) > now()""", (result.request_ids,)).fetchone()
    paused = next((why for key, why in repository.paused_channels(conn).items() if key in waiting_on), None)
    active = counts.get("pending", 0) + counts.get("processing", 0)
    # Si son muchas, se muestra solo la primera llamada y el resto queda en los totales
    many = sum(counts.values()) > SHOWN
    shown = result.request_ids[:1] if many else result.request_ids
    rows = repository.history(conn, result.company_id, request_ids=shown)[:SHOWN]
    real = config.EMAIL_PROVIDER == "sendgrid" and any(
        row["channel"] == "email" and not (row["address"] or TEST_DOMAIN).endswith(TEST_DOMAIN) for row in rows
    )
    lines = [escape(line) for line in result.lines]
    people, by_channel = delivery_mix(conn, result)
    repeated = not counts and conn.execute(  # se registró la solicitud, pero no creó avisos
        "SELECT 1 FROM notification_requests WHERE id = ANY(%s) LIMIT 1", (result.request_ids,)).fetchone()
    order = sending_order(conn, result) if many and not active else None
    if order:
        lines.append(order)
    content = (
        f"<h1>{escape(result.title)}</h1>"
        f"<p><b>Empresa:</b> {COMPANIES[result.company_id]}</p>"
        f"<p><b>Qué debería pasar:</b> {escape(result.expected)}</p>"
        f'<ul class="lines">{"".join(f"<li>{line}</li>" for line in lines)}</ul>'
        + (render_progress(counts, retrying, real, paused, due[0] if due else None, summary(people, by_channel))
           if counts else REPEATED if repeated else "")
        + "\n".join(web.render_row(row, people=Handler.people) for row in rows)
        + f'<p class="next"><a class="button" href="/?company={result.company_id}">Ver el historial de '
          f'{COMPANIES[result.company_id]}</a> <a href="{escape(result.back)}">Volver al simulador</a></p>'
    )
    live = LIVE if active else ""
    return PAGE.substitute(style=web.STYLE, nav=top("/enviar"), title="Resultado", refresh=live, content=content)


def render_progress(
    counts: dict[str, int], retrying: bool, real: bool, paused: str | None, due: datetime | None,
    mix: str = "",
) -> str:
    """Panel que muestra el envío mientras ocurre. `data-phase` guía a simulador.js."""
    waiting = counts.get("pending", 0) + counts.get("processing", 0)
    total = sum(count for status, count in counts.items() if status not in ("standby", "unused"))
    done = total - waiting
    provider, how = ("SendGrid", " por SendGrid") if real else ("Proveedor simulado", " (simulado)")
    if counts.get("processing"):
        phase, label = "sending", f"Enviando{how}…"
    elif paused is not None:
        phase, label = "paused", "Canal en pausa: el proveedor rechazó la clave"
    elif due:
        local = due.astimezone(ZoneInfo(config.TIMEZONE))
        phase, label = "scheduled", f"Programado para el {local:%d-%m-%Y a las %H:%M:%S}"
    elif retrying:
        phase, label = "retry", "El proveedor falló. Esperando para reintentar…"
    elif waiting:
        phase, label = "queued", "En cola, por salir…"
    elif counts.get("sent"):
        phase, label = "done", f"✓ Enviado{how}"
    else:
        phase, label = "none", "Terminado, sin envíos"
    detail = " · ".join(f"{web.STATUSES[key]}: {count}" for key, count in sorted(counts.items()))
    if phase == "paused":
        detail += f" · {escape(paused or '')}. Nada se pierde: sale solo cuando el canal vuelva."
    return f"""<section class="progress {phase}" data-phase="{phase}" role="status">
  <div class="route"><span>Central</span><i><b>✉</b></i><span>{provider}</span></div>
  <strong>{label}</strong>
  <progress value="{done}" max="{total}"></progress>
  <p>{mix}</p>
  <p>{done} de {total} listos · {detail}</p>
</section>"""


def delivery_mix(conn: psycopg.Connection, result: Result) -> tuple[int, dict[str, int]]:
    """Cuántas personas y cuántos envíos por canal, sin contar los respaldos que no se usaron."""
    rows = conn.execute(
        """SELECT d.channel, count(*) FROM deliveries d JOIN notifications n ON n.id = d.notification_id
           WHERE d.status NOT IN ('standby', 'unused') AND n.request_id = ANY(%s)
           GROUP BY d.channel ORDER BY d.channel""", (result.request_ids,)).fetchall()
    people = conn.execute(
        "SELECT count(DISTINCT recipient_id) FROM notifications WHERE request_id = ANY(%s)", (result.request_ids,)
    ).fetchone()
    return (people[0] if people else 0), {channel: count for channel, count in rows}


def summary(people: int, by_channel: Mapping[str, int]) -> str:
    """Una persona puede recibir por varios canales: "2 personas · 4 envíos: 2 por correo y 2 por Slack"."""
    names = {**CHANNEL_NAMES, "email": "correo"}
    parts = [f"{count} por {names.get(channel, channel)}" for channel, count in by_channel.items()]
    total = sum(by_channel.values())
    channels = " y ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
    return (f"{people} persona{'' if people == 1 else 's'} · {total} envío{'' if total == 1 else 's'}: {channels}")


def sending_order(conn: psycopg.Connection, result: Result) -> str | None:
    """Lugar en que salió la primera llamada entre todas las del caso."""
    row = conn.execute(
        """WITH sent AS (
               SELECT n.request_id, row_number() OVER (ORDER BY e.occurred_at, e.id) AS place,
                      count(*) OVER () AS total
               FROM delivery_events e
               JOIN deliveries d ON d.id = e.delivery_id
               JOIN notifications n ON n.id = d.notification_id
               WHERE e.event = 'sent' AND n.request_id = ANY(%s)
           )
           SELECT place, total FROM sent WHERE request_id = %s""",
        (result.request_ids, result.request_ids[0]),
    ).fetchone()
    return (
        f"<b>Se encoló última y salió en el lugar {row[0]} de {row[1]}.</b> "
        f"El worker toma lotes de {config.WORKER_BATCH}, primero lo crítico, y los envía en paralelo."
    ) if row else None


class Handler(web.Handler):
    nav = top("/")
    companies = COMPANIES
    people = {id_: person.first_name for id_, person in PEOPLE.items()}
    scripts = f"{web.Handler.scripts} {web.script_hash(SCRIPT)}"

    def start(self, company_id: int) -> str:
        name = COMPANIES[company_id]
        return (
            f"<h2>{name} aún no tiene envíos</h2>"
            "<p>El historial se llena con lo que envíes desde el simulador.</p>"
            f'<a class="button" href="/enviar?company={company_id}">Simular un envío de {name}</a>'
        )

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == "/enviar":
            query = parse_qs(url.query)
            company, team = query.get("company", [str(COMPANY)])[0], query.get("team", ["personas"])[0]
            if company not in map(str, COMPANIES) or team not in TEAMS:
                return self.respond(400, "Empresa o equipo desconocido")
            with repository.connect() as conn:
                return self.respond(200, render_simulator(
                    repository.disabled_channels(conn), repository.paused_channels(conn), int(company), team,
                    used_today(conn, int(company))))
        if url.path == "/resultado":
            result = RESULTS.get(url.query)
            if not result:
                return self.redirect("/enviar")
            with repository.connect() as conn:
                return self.respond(200, render_result(conn, result))
        super().do_GET()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        form = parse_qs(self.rfile.read(min(length, 10_000)).decode(errors="replace"))
        if urlsplit(self.path).path != "/enviar":
            return self.respond(404, "No existe")
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return self.respond(403, "Solo se puede enviar desde el simulador")
        company = form.get("company", [str(COMPANY)])[0]
        if company not in map(str, COMPANIES):
            return self.respond(400, "Empresa desconocida")
        team = form.get("team", ["personas"])[0]
        if team not in TEAMS:
            return self.respond(400, "Equipo desconocido")
        back = f"/enviar?company={company}&team={team}"
        if form.get("channel", [""])[0] in CHANNEL_NAMES:
            with repository.connect() as conn:
                repository.set_channel(conn, form["channel"][0], form.get("state") == ["on"])
            return self.redirect(back)
        try:
            if "case" in form:
                result = run_case(form["case"][0])
            elif "real" in form:
                result = send_real(form["real"][0], form["address"][0].strip())
            else:
                people = [PEOPLE[int(value)] for value in form.get("person", [])]
                if any(person.company_id != int(company) for person in people):
                    raise KeyError("persona de otra empresa")
                when = form.get("send_at", [""])[0]
                send_at = datetime.fromisoformat(when).replace(tzinfo=ZoneInfo(config.TIMEZONE)) if when else None
                with repository.connect() as conn:
                    disabled, used = repository.disabled_channels(conn), used_today(conn, int(company))
                expected = " · ".join(
                    f"{person.first_name}: {recorrido.forecast(TEAMS[team][2], person, disabled,
                                                               used.get(person.id, 0), LIMITS.get(int(company))).verdict}"
                    for person in people)
                result = send_as_team(team, people, form["text"][0], send_at, uuid.UUID(form["idempotency_id"][0]))
                result.company_id, result.back, result.expected = int(company), back, expected
        except ValueError as error:  # lo que un módulo recibiría al llamar mal a send()
            result = Result("La central rechazó el envío", "No se guarda nada.", [str(error)], back=back)
        except KeyError:
            return self.respond(400, "Datos incompletos o desconocidos")
        key = uuid.uuid4().hex
        RESULTS[key] = result
        self.redirect(f"/resultado?{key}")

    def redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with repository.connect() as conn:
        clima.create_schema(conn)
        for company, limit in LIMITS.items():
            repository.set_daily_limit(conn, company, limit)
    logging.info("Simulador en http://localhost:%d/enviar", args.port)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
