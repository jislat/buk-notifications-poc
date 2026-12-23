"""Personas de prueba. En el monolito saldrían de su tabla de usuarios."""
from central import Recipient

COMPANY = 1
ana = Recipient(1, COMPANY, "Ana", {"email": "ana@example.com"})
pedro = Recipient(2, COMPANY, "Pedro", {"email": "pedro@example.com"})
luisa = Recipient(3, COMPANY, "Luisa", {"email": "temporal@example.com"})  # el proveedor falla
mario = Recipient(4, COMPANY, "Mario", {"email": "invalido@example.com"})  # correo rechazado
sofia = Recipient(5, COMPANY, "Sofía")  # no tiene correo

PEOPLE = {person.id: person for person in (ana, pedro, luisa, mario, sofia)}
