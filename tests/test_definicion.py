"""Parte 1.1: definir notificaciones."""
import pytest

from ayuda import definition
from central.definition import DefinitionError


@pytest.mark.parametrize("changes", [
    {"title": ""}, 
    {"body": "Hola {nombre"}, {"body": "{a.b}"}, {"priority": "urgente"},
    {"unique_by": ("login id",)}, {"unique_by": "login_id"},
])
def test_definicion_incorrecta_falla_al_iniciar(changes):
    with pytest.raises(DefinitionError):
        definition(**changes)


def test_clave_repetida_falla_al_iniciar():
    definition(key="repetida")
    with pytest.raises(DefinitionError, match="ya está definida"):
        definition(key="repetida")
