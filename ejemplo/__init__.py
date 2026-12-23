"""Representa al monolito: varios equipos usando la central."""
from central import policy

from . import clima, personas, seguridad  # noqa: F401  (carga las definiciones)

policy.validate()  # al iniciar: falla si alguna notificación quedó sin canal
