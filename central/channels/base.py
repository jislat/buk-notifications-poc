from typing import Protocol

from ..models import Message, SendResult


class Channel(Protocol):
    """Contrato único: el worker no sabe a qué proveedor le habla."""
    key: str

    def send(self, message: Message) -> SendResult: ...
