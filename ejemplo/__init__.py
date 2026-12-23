"""Representa al monolito: varios equipos usando la central."""
from central import policy

from . import canales, clima, otros_equipos, personas, seguridad  # noqa: F401  (carga canales y definiciones)

policy.validate()  # al iniciar: falla si alguna notificación quedó sin canal
