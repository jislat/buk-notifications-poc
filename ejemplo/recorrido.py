"""Anticipa por dónde le llegará un aviso a cada persona, para mostrarlo antes de enviar.

Usa las reglas reales de `policy`. `tests/test_recorrido.py` comprueba que coincida con lo que hace el worker.
"""
from dataclasses import dataclass

from central import Recipient, policy

NAMES = {"email": "Correo", "slack": "Slack", "whatsapp": "WhatsApp", "sms": "SMS"}


@dataclass(frozen=True)
class Step:
    channel: str
    state: str  # sent, off, rejected, missing, reserve
    note: str


@dataclass(frozen=True)
class Forecast:
    steps: list[Step]
    verdict: str

    @property
    def arrives(self) -> list[str]:
        return [step.channel for step in self.steps if step.state == "sent"]


def problem(channel: str, address: str | None, disabled: set[str]) -> Step | None:
    """Por qué este canal no sirve, si no sirve."""
    if channel in disabled:
        return Step(channel, "off", "apagado")
    if address is None:
        return Step(channel, "missing", "sin dirección")
    if address.startswith("invalido@"):
        return Step(channel, "rejected", "inválido")
    if address.startswith("temporal@"):
        return Step(channel, "rejected", "proveedor caído")
    return None


def forecast(
    category: str, person: Recipient, disabled: set[str], used: int = 0, limit: int | None = None
) -> Forecast:
    route = policy.route_for(category)
    if route.limited and limit is not None and used >= limit:
        steps = [Step(channel, "off", "límite diario") for channel in route.channels]
        return Forecast(steps, f"No le llega: ya recibió {used} de {limit} avisos hoy")
    steps, failed = [], 0
    for channel in route.channels:
        bad = problem(channel, person.addresses.get(channel), disabled)
        failed += bad is not None
        steps.append(bad or Step(channel, "sent", "le llega"))
    for channel in route.fallback:  # cada canal que falla activa el siguiente respaldo que la persona tenga
        bad = problem(channel, person.addresses.get(channel), disabled)
        if not failed or (bad and bad.state == "missing"):
            steps.append(bad if bad and bad.state == "missing" else Step(channel, "reserve", "respaldo"))
        elif bad:
            steps.append(bad)
        else:
            steps.append(Step(channel, "sent", "le llega"))
            failed -= 1
    arrives = [NAMES[step.channel] for step in steps if step.state == "sent"]
    return Forecast(steps, f"Le llega por {' y '.join(arrives)}" if arrives else "No le llega")


def rule(category: str) -> str:
    """La regla de la categoría, en una frase."""
    route = policy.route_for(category)
    channels = " y ".join(NAMES[key] for key in route.channels)
    text = f"Sale por <b>{channels}</b>{' a la vez' if len(route.channels) > 1 else ''}. "
    if route.fallback:
        return text + f"Si no se puede, prueba con <b>{'</b> y después <b>'.join(NAMES[k] for k in route.fallback)}</b>."
    return text + "No tiene respaldo: si no se puede, no se envía."


def used_channels(category: str) -> tuple[str, ...]:
    route = policy.route_for(category)
    return route.channels + route.fallback
