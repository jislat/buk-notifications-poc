"""Empresas y personas ficticias. En el monolito saldrían de sus tablas."""
from central import Recipient

COMPANIES = {1: "Viñedos Aurora", 2: "Transportes Cóndor", 3: "Clínica Araucaria", 4: "Estudio Lenga"}
LIMITS = {3: 3, 4: 1}  # máximo de avisos al día por persona; las demás no tienen
COMPANY = 1  # la que usan la demo y los casos borde


def person(number: int, name: str, **addresses: str) -> Recipient:
    return Recipient(number, COMPANY, name, addresses)


ana = person(1, "Ana", email="ana@example.com", slack="U01ANA", whatsapp="+56900000001", sms="+56900000001")
pedro = person(2, "Pedro", email="pedro@example.com", slack="U02PEDRO")
luisa = person(3, "Luisa", email="temporal@example.com")  # el proveedor falla
mario = person(4, "Mario", email="invalido@example.com")  # correo rechazado
sofia = person(5, "Sofía")  # sin ninguna dirección
carla = person(6, "Carla", email="invalido@example.com", whatsapp="+56900000006", sms="+56900000006")
diego = person(7, "Diego", sms="+56900000007")
elena = Recipient(8, 2, "Elena", {"email": "elena@example.com"})  # de otra empresa

PEOPLE = {someone.id: someone for someone in (ana, pedro, luisa, mario, sofia, carla, diego)}
