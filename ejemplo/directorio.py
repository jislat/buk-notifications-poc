"""Personas de prueba. En el monolito saldrían de su tabla de usuarios."""
from central import Recipient

COMPANY = 1


def person(number: int, name: str, **addresses: str) -> Recipient:
    return Recipient(number, COMPANY, name, addresses)


ana = person(1, "Ana", email="ana@example.com", slack="U01ANA", whatsapp="+56900000001", sms="+56900000001")
pedro = person(2, "Pedro", email="pedro@example.com", slack="U02PEDRO")
luisa = person(3, "Luisa", email="temporal@example.com")  # el proveedor falla
mario = person(4, "Mario", email="invalido@example.com")  # correo rechazado
sofia = person(5, "Sofía")  # sin ninguna dirección
carla = person(6, "Carla", email="invalido@example.com", whatsapp="+56900000006", sms="+56900000006")
diego = person(7, "Diego", sms="+56900000007")

PEOPLE = {someone.id: someone for someone in (ana, pedro, luisa, mario, sofia, carla, diego)}
