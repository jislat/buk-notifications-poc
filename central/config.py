"""Configuración por variables de entorno."""
import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/central")

EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "fake")  # fake | sendgrid
EMAIL_FROM = os.getenv("EMAIL_FROM", "notificaciones@example.com")
SENDGRID_API_KEY = os.getenv("SENDGRID_API_KEY", "")
FAKE_LATENCY_SECONDS = float(os.getenv("FAKE_LATENCY_SECONDS", "0"))
OUTBOX_DIR = os.getenv("OUTBOX_DIR", "outbox")  # correos simulados, para verlos

# Canales apagados, separados por coma. En la solución final es la tabla `channels`.
DISABLED_CHANNELS = {c.strip() for c in os.getenv("DISABLED_CHANNELS", "").split(",") if c.strip()}

MAX_RECIPIENTS = 1000
MAX_ATTEMPTS = 5
RETRY_BASE_SECONDS = float(os.getenv("RETRY_BASE_SECONDS", "30"))
RETRY_MAX_SECONDS = 3600.0

# El plazo debe superar con holgura lo que tarda un lote completo:
# 100 envíos / 20 hilos * 10 s de timeout = 50 s en el peor caso.
LEASE_SECONDS = 300
WORKER_BATCH = int(os.getenv("WORKER_BATCH", "100"))
WORKER_THREADS = int(os.getenv("WORKER_THREADS", "20"))
