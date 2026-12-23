"""Empresas y personas ficticias. En el monolito saldrían de sus tablas."""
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
