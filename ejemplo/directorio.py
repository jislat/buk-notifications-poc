"""Empresas y personas. En el monolito saldrían de sus tablas.

Las de este archivo son ficticias; las que se agregan desde el simulador se guardan en `people`.
"""
import re

import psycopg
from psycopg.types.json import Jsonb

from central import Recipient

COMPANIES = {1: "Viñedos Aurora", 2: "Transportes Cóndor", 3: "Clínica Araucaria", 4: "Estudio Lenga"}
LIMITS = {3: 3, 4: 1}  # máximo de avisos al día por persona; las demás no tienen
COMPANY = 1  # la que usan la demo y los casos borde


def person(number: int, name: str, company: int = COMPANY, **addresses: str) -> Recipient:
    return Recipient(number, company, name, addresses)


ana = person(1, "Ana", email="ana@example.com", slack="U01ANA", whatsapp="+56900000001", sms="+56900000001")
pedro = person(2, "Pedro", email="pedro@example.com", slack="U02PEDRO")
luisa = person(3, "Luisa", email="temporal@example.com")  # el proveedor falla
mario = person(4, "Mario", email="invalido@example.com")  # correo rechazado
sofia = person(5, "Sofía")  # sin ninguna dirección
carla = person(6, "Carla", email="invalido@example.com", whatsapp="+56900000006", sms="+56900000006")
diego = person(7, "Diego", sms="+56900000007")
elena = person(8, "Elena", company=2, email="elena@example.com", slack="U08ELENA")
tomas = person(9, "Tomás", company=2, email="tomas@example.com", sms="+56900000009")
francisca = person(10, "Francisca", company=3, email="francisca@example.com", slack="U10FRAN", whatsapp="+56900000010")
ignacio = person(11, "Ignacio", company=3, email="ignacio@example.com")
camila = person(12, "Camila", company=4, email="camila@example.com", slack="U12CAMILA")
rodrigo = person(13, "Rodrigo", company=4, email="rodrigo@example.com")

PEOPLE = {
    someone.id: someone
    for someone in (ana, pedro, luisa, mario, sofia, carla, diego,
                    elena, tomas, francisca, ignacio, camila, rodrigo)
}


def create_schema(conn: psycopg.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS people (
               id bigint GENERATED ALWAYS AS IDENTITY (START WITH 100) PRIMARY KEY,
               company_id bigint NOT NULL,
               first_name text NOT NULL,
               addresses jsonb NOT NULL
           )"""
    )


def load(conn: psycopg.Connection) -> None:
    """Suma al directorio las personas agregadas antes."""
    for id_, company, name, addresses in conn.execute("SELECT id, company_id, first_name, addresses FROM people"):
        PEOPLE[id_] = Recipient(id_, company, name, addresses)


def register(conn: psycopg.Connection, company: int, name: str, email: str, phone: str, slack: str) -> Recipient:
    """Agrega una persona a la empresa. Solo el nombre y un dato de contacto son obligatorios."""
    name, email, phone, slack = name.strip(), email.strip(), re.sub(r"[\s()-]", "", phone), slack.strip()
    if not 1 <= len(name) <= 40:
        raise ValueError("Escribe un nombre de hasta 40 letras")
    if email and (len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
        raise ValueError(f"El correo {email!r} no es válido")
    if phone and not re.fullmatch(r"\+?\d{8,15}", phone):
        raise ValueError(f"El teléfono {phone!r} no es válido: usa el formato +56912345678")
    if len(slack) > 40:
        raise ValueError("El usuario de Slack es demasiado largo")
    found = {"email": email, "slack": slack, "whatsapp": phone, "sms": phone}
    addresses = {channel: address for channel, address in found.items() if address}
    if not addresses:
        raise ValueError("Escribe al menos un correo, un teléfono o un usuario de Slack")
    row = conn.execute(
        "INSERT INTO people (company_id, first_name, addresses) VALUES (%s, %s, %s) RETURNING id",
        (company, name, Jsonb(addresses)),
    ).fetchone()
    assert row
    PEOPLE[row[0]] = Recipient(row[0], company, name, addresses)
    return PEOPLE[row[0]]
