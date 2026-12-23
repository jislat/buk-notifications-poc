"""Reglas de envío: por dónde sale cada categoría y qué pasa si no se puede.

En la solución final viven en tablas. Aquí son configuración en código.
"""
from collections.abc import Mapping
from dataclasses import dataclass

from .channels import CHANNELS
from .definition import REGISTRY, DefinitionError


@dataclass(frozen=True)
class Route:
    channels: tuple[str, ...]  # se usan todos a la vez
    fallback: tuple[str, ...] = ()  # en orden, uno por cada canal que no se pudo usar
    limited: bool = True  # falso en lo crítico: no lo frena el límite diario


@dataclass(frozen=True)
class Plan:
    """Una entrega por crear: por qué canal y en qué estado parte."""
    channel: str
    address: str | None
    status: str  # pending, standby (respaldo en reserva) o no_address
    reason: str | None = None
    fallback_order: int | None = None


ROUTES: dict[str, Route] = {
    "celebration": Route(("email",)),
    "survey": Route(("email",)),
    "security": Route(("email",), limited=False),
}


def route_for(category: str) -> Route:
    if category not in ROUTES or not ROUTES[category].channels:
        raise DefinitionError(f"La categoría {category!r} no tiene canales")
    return ROUTES[category]


def plan(category: str, addresses: Mapping[str, str]) -> list[Plan]:
    """Canales para una persona, según las direcciones que tiene."""
    route = route_for(category)
    plans, missing = [], []
    for channel in route.channels:
        if channel in addresses:
            plans.append(Plan(channel, addresses[channel], "pending"))
        else:
            plans.append(Plan(channel, None, "no_address", f"falta la dirección de {channel}"))
            missing.append(channel)
    for order, channel in enumerate(route.fallback, 1):
        if channel not in addresses:
            continue
        if missing:  # reemplaza de inmediato al canal sin dirección
            reason = f"reemplaza a {missing.pop(0)}: sin dirección"
            plans.append(Plan(channel, addresses[channel], "pending", reason, order))
        else:
            plans.append(Plan(channel, addresses[channel], "standby", None, order))
    return plans


def block_reason(channel: str, disabled: set[str]) -> str | None:
    """Motivo para no enviar, revisado justo antes de cada envío.

    Aquí irían también las preferencias. El límite diario necesita contar en la
    base, así que está en `repository.over_daily_limit`.
    """
    if channel in disabled:
        return "canal apagado"
    return None


def validate() -> None:
    """Se ejecuta al iniciar: ninguna notificación puede quedar sin canal."""
    for notification in REGISTRY.values():
        route = route_for(notification.category)
        for channel in route.channels + route.fallback:
            if channel not in CHANNELS:
                raise DefinitionError(f"{notification.category}: el canal {channel!r} no existe")
