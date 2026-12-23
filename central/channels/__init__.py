"""Canales disponibles. Para agregar uno: crear el adaptador y registrarlo aquí."""
from .base import Channel
from .email import EmailChannel

CHANNELS: dict[str, Channel] = {channel.key: channel for channel in (EmailChannel(),)}

__all__ = ["CHANNELS", "Channel"]
