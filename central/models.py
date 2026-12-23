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
