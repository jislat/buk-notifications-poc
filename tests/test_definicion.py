"""Parte 1.1: definir notificaciones."""
import pytest

from ayuda import definition
from central.definition import DefinitionError


@pytest.mark.parametrize("changes", [
    {"title": ""}, {"event_key": " "},
    {"body": "Hola {nombre"}, {"body": "{a.b}"}, {"priority": "urgente"},
])
def test_definicion_incorrecta_falla_al_iniciar(changes):
    with pytest.raises(DefinitionError):
        definition(**changes)


def test_clave_repetida_falla_al_iniciar():
    definition(key="repetida")
    with pytest.raises(DefinitionError, match="ya está definida"):
        definition(key="repetida")
