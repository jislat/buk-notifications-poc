from abc import ABC, abstractmethod

from ..models import Message, SendResult


class Channel(ABC):
    """Contrato único: el worker no sabe a qué proveedor le habla."""
    key: str

    @abstractmethod
    def send(self, message: Message) -> SendResult:
        """Entrega el mensaje al proveedor y dice cómo resultó."""
