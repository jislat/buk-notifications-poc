"""Casos borde del simulador. Cada uno usa la central igual que un módulo real."""
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import psycopg

from central import Recipient, repository
from central.definition import MissingVariables
from central.models import SendSummary

from . import clima, personas, seguridad
from .canales import CHANNELS
from .directorio import COMPANY, ana, carla, diego, luisa, mario, pedro, person, sofia


@dataclass
class Result:
    """Lo que muestra la página de resultado."""
    title: str
    expected: str
    lines: list[str] = field(default_factory=list)  # lo que respondió la central
    request_ids: list[int] = field(default_factory=list)  # envíos que se siguen en vivo
    company_id: int = COMPANY

    def add(self, label: str, summary: SendSummary) -> None:
        self.request_ids.append(summary.request_id)
        self.lines.append(
            f"{label}: {summary.created} nuevas, {summary.duplicates} repetidas, "
            f"{summary.no_address} sin dirección"
        )


@dataclass(frozen=True)
class Case:
    title: str
    expected: str
    run: Callable[[psycopg.Connection, Result], None]


def login_id() -> str:
    return uuid.uuid4().hex[:8]


def survey_request(conn: psycopg.Connection, survey_id: int) -> int:
    """La llamada a send() que hizo create_survey."""
    row = conn.execute(
        """SELECT id FROM notification_requests
           WHERE type_key = 'survey_invite' AND data->>'survey_id' = %s""",
        (str(survey_id),),
    ).fetchone()
    assert row
    return row[0]


def counts(conn: psycopg.Connection) -> str:
    row = conn.execute(
        "SELECT (SELECT count(*) FROM surveys), (SELECT count(*) FROM notification_requests)"
    ).fetchone()
    assert row
    return f"{row[0]} encuestas y {row[1]} solicitudes"


def repeated_call(conn: psycopg.Connection, result: Result) -> None:
    same_login = login_id()
    result.add("Primera llamada", seguridad.alert_new_login([ana, pedro], "Santiago", same_login, conn))
    result.add("Segunda llamada", seguridad.alert_new_login([ana, pedro], "Santiago", same_login, conn))


def simultaneous_calls(conn: psycopg.Connection, result: Result) -> None:
    same_login, start = login_id(), threading.Barrier(2)
    summaries: dict[str, SendSummary] = {}

    def call(name: str, people: list[Recipient]) -> None:
        start.wait(timeout=5)
        summaries[name] = seguridad.alert_new_login(people, "Lima", same_login)

    threads = [
        threading.Thread(target=call, args=("Servidor A (Ana, Pedro)", [ana, pedro])),
        threading.Thread(target=call, args=("Servidor B (Pedro, Ana)", [pedro, ana])),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for name, summary in sorted(summaries.items()):
        result.add(name, summary)


def provider_down(conn: psycopg.Connection, result: Result) -> None:
    result.add("send()", seguridad.alert_new_login([luisa], "Quito", login_id(), conn))


def bad_address(conn: psycopg.Connection, result: Result) -> None:
    result.add("send()", seguridad.alert_new_login([mario, ana], "Quito", login_id(), conn))


def no_address(conn: psycopg.Connection, result: Result) -> None:
    result.add("send()", seguridad.alert_new_login([sofia, ana], "Quito", login_id(), conn))


def missing_data(conn: psycopg.Connection, result: Result) -> None:
    before = counts(conn)
    try:
        personas.BirthNotification.send([ana], {}, conn=conn)  # falta `year`
    except MissingVariables as error:
        result.lines.append(f"send() falló: {error}")
    result.lines += [f"Antes: {before}", f"Después: {counts(conn)}"]


def business_rollback(conn: psycopg.Connection, result: Result) -> None:
    before = counts(conn)
    try:
        with conn.transaction():
            clima.create_survey(conn, "Encuesta fallida", "2026-12-31", [ana, pedro], "jefa@example.com")
            result.lines.append(f"Dentro de la transacción: {counts(conn)}")
            raise RuntimeError("falla posterior")
    except RuntimeError as error:
        result.lines.append(f"El módulo falló después de notificar: {error}")
    result.lines += [f"Antes: {before}", f"Después: {counts(conn)}"]


def channel_off(conn: psycopg.Connection, result: Result) -> None:
    repository.set_channel(conn, "email", False)
    result.lines.append("Correo apagado. Queda así hasta que lo enciendas o pruebes otro caso.")
    result.add("send()", seguridad.alert_new_login([ana, pedro], "Bogotá", login_id(), conn))


def several_channels(conn: psycopg.Connection, result: Result) -> None:
    survey_id = clima.create_survey(conn, "Clima 2026", "2026-12-31", [ana, pedro], "jefa@example.com")
    result.request_ids.append(survey_request(conn, survey_id))
    result.lines.append("El equipo Clima solo llamó a send(): no eligió los canales")


def hierarchy(conn: psycopg.Connection, result: Result) -> None:
    for channel in ("email", "whatsapp"):
        repository.set_channel(conn, channel, False)
    result.lines.append("Correo y WhatsApp apagados. Quedan así hasta que los enciendas o pruebes otro caso.")
    result.add("send()", seguridad.alert_new_login([ana], "Bogotá", login_id(), conn))


def fallback_after_rejection(conn: psycopg.Connection, result: Result) -> None:
    result.add("send()", seguridad.alert_new_login([carla], "Montevideo", login_id(), conn))


def fallback_without_address(conn: psycopg.Connection, result: Result) -> None:
    result.add("send()", seguridad.alert_new_login([diego], "Asunción", login_id(), conn))


def urgent_first(conn: psycopg.Connection, result: Result) -> None:
    first = uuid.uuid4().int % 10**12 + 1000  # personas nuevas en cada prueba
    crowd = [person(first + i, f"Persona {i}", email=f"p{i}@example.com") for i in range(300)]
    with conn.transaction():  # el worker ve todo a la vez
        birthdays = personas.BirthNotification.send(crowd, {"year": 2026}, source="personas", conn=conn)
        result.add("Primero, 300 cumpleaños", birthdays)
        result.add("Después, la alerta", seguridad.alert_new_login([pedro], "Madrid", login_id(), conn))
    result.request_ids.reverse()  # la alerta es la que se muestra


def dead_worker(conn: psycopg.Connection, result: Result) -> None:
    """Deja la entrega como si un worker la hubiera tomado y muerto antes de enviar."""
    with conn.transaction():
        summary = seguridad.alert_new_login([ana], "Buenos Aires", login_id(), conn)
        conn.execute(
            """UPDATE deliveries SET status = 'processing', attempts = 1,
                      locked_until = now() + interval '8 seconds'
               WHERE status = 'pending'
                 AND notification_id IN (SELECT id FROM notifications WHERE request_id = %s)""",
            (summary.request_id,),
        )
        conn.execute(
            """INSERT INTO delivery_events (delivery_id, event, detail)
               SELECT d.id, 'processing', 'simulado: el worker la tomó y murió'
               FROM deliveries d JOIN notifications n ON n.id = d.notification_id
               WHERE n.request_id = %s AND d.status = 'processing'""",
            (summary.request_id,),
        )
    result.add("send()", summary)


CASES: dict[str, Case] = {
    "repetida": Case("Llamar dos veces por error",
        "La segunda llamada no crea nada: cada persona recibe un solo correo.", repeated_call),
    "simultaneas": Case("Dos servidores a la vez",
        "Llaman con las mismas personas en orden inverso. No se bloquean y no hay repetidos.",
        simultaneous_calls),
    "proveedor": Case("Proveedor caído",
        "Reintenta con espera creciente y, al quinto intento, queda fallido con su causa.", provider_down),
    "invalido": Case("Correo inválido",
        "El de Mario falla sin reintentos. El de Ana sale igual.", bad_address),
    "sin-correo": Case("Persona sin correo",
        "El de Sofía no se puede enviar porque falta su dirección. El de Ana sale igual.", no_address),
    "faltan-datos": Case("Faltan datos",
        "send() avisa qué falta y no guarda nada.", missing_data),
    "revertir": Case("El negocio falla después de notificar",
        "Se revierten la encuesta y sus avisos. Los totales quedan como antes.", business_rollback),
    "canales": Case("Varios canales a la vez",
        "Cada persona recibe la encuesta por correo y por Slack: una notificación, dos envíos.",
        several_channels),
    "canal": Case("Apagar el correo",
        "La alerta de Ana sale por WhatsApp, su respaldo. La de Pedro se omite: no tiene otro canal.",
        channel_off),
    "jerarquia": Case("Apagar el correo y WhatsApp",
        "La alerta baja por la jerarquía: correo, WhatsApp y finalmente SMS.", hierarchy),
    "rechazo": Case("Correo inválido con respaldo",
        "El correo de Carla se rechaza y su alerta sale por WhatsApp.", fallback_after_rejection),
    "solo-sms": Case("Persona que solo tiene SMS",
        "La alerta de Diego sale directo por SMS, el primer respaldo que tiene.", fallback_without_address),
    "urgente": Case("Un aviso crítico tras 300 cumpleaños",
        "La alerta sale en el primer lote, aunque se encoló al final.", urgent_first),
    "worker": Case("Un worker muere a medio camino",
        "Otro retoma el envío al vencer el plazo. Aquí son 8 segundos; lo normal son 5 minutos.", dead_worker),
}


def run_case(key: str) -> Result:
    case = CASES[key]
    result = Result(case.title, case.expected)
    with psycopg.connect(repository.config.DATABASE_URL, autocommit=True) as conn:
        for channel in CHANNELS:  # cada caso parte con todos los canales encendidos
            repository.set_channel(conn, channel, True)
        case.run(conn, result)
    return result


def send_as_team(team: str, people: list[Recipient], text: str) -> Result:
    """Envío libre: lo que haría cada equipo desde su módulo."""
    names = ", ".join(person.first_name for person in people) or "nadie"
    result = Result(f"Envío del equipo {team.capitalize()}", f"Destinatarios: {names}.")
    with psycopg.connect(repository.config.DATABASE_URL, autocommit=True) as conn:
        if team == "personas":
            result.add("send()", personas.celebrate_birthdays(people, date(int(text), 1, 1)))
        elif team == "clima":
            survey_id = clima.create_survey(conn, text, "2026-12-31", people, "simulador")
            result.request_ids.append(survey_request(conn, survey_id))
            result.lines.append(f"Encuesta {survey_id} creada junto con sus avisos")
        else:
            result.add("send()", seguridad.alert_new_login(people, text, login_id(), conn))
    return result
