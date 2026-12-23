"""Objetos que viajan entre capas. No dependen de la base ni de proveedores."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Recipient:
    """Persona a notificar. `addresses` tiene una dirección por canal."""
    id: int
    company_id: int
    first_name: str
    addresses: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Content:
    """Contenido neutral: cada canal decide cómo mostrarlo."""
    title: str
    body: str


@dataclass(frozen=True)
class Message:
    """Lo que recibe cualquier canal."""
    delivery_id: int
    address: str
    content: Content


@dataclass(frozen=True)
class SendResult:
    """Lo que responde cualquier canal."""
    ok: bool
    provider_message_id: str | None = None
    error: str | None = None
    retryable: bool = False
    channel_down: bool = False  # clave vencida o cuenta bloqueada: afecta a todos los envíos, no a este


@dataclass(frozen=True)
class SendSummary:
    """Lo que devuelve send(): qué se registró, no qué se entregó."""
    request_id: int
    created: int
    duplicates: int
    no_address: int
