import pytest

from central.definition import REGISTRY


@pytest.fixture(autouse=True)
def clean_registry():
    """Cada prueba puede definir notificaciones sin afectar a las demás."""
    before = dict(REGISTRY)
    yield
    REGISTRY.clear()
    REGISTRY.update(before)
