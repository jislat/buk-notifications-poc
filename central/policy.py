"""Reglas de envío: qué canales usa cada categoría.

En la solución final viven en tablas. Aquí son configuración en código.
"""
from . import config
from .channels import CHANNELS
from .definition import REGISTRY, DefinitionError

CATEGORY_CHANNELS: dict[str, tuple[str, ...]] = {
    "celebration": ("email",),
    "survey": ("email",),
    "security": ("email",),
}


def channels_for(category: str) -> tuple[str, ...]:
    if category not in CATEGORY_CHANNELS:
        raise DefinitionError(f"La categoría {category!r} no tiene canales")
    return CATEGORY_CHANNELS[category]


def block_reason(channel: str) -> str | None:
    """Motivo para no enviar, revisado justo antes de cada envío.

    Aquí irían también las preferencias y los límites diarios (parte 2).
    """
    if channel in config.DISABLED_CHANNELS:
        return "canal apagado"
    return None


def validate() -> None:
    """Se ejecuta al iniciar: ninguna notificación puede quedar sin canal."""
    for notification in REGISTRY.values():
        for channel in channels_for(notification.category):
            if channel not in CHANNELS:
                raise DefinitionError(f"{notification.category}: el canal {channel!r} no existe")
