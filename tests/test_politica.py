"""Reglas de canales por categoría."""
import pytest

from ayuda import definition
from central import policy
from central.definition import DefinitionError


def test_categoria_sin_canales_falla_al_iniciar():
    definition(category="inexistente")
    with pytest.raises(DefinitionError):
        policy.validate()
