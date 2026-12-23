"""Proceso que toma envíos pendientes, los entrega y registra el resultado."""
import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import psycopg

from . import config, policy, repository
from .channels import CHANNELS
from .models import SendResult
from .repository import ClaimedDelivery

log = logging.getLogger("central.worker")


def retry_delay(attempt: int) -> float:
    """Espera creciente, con variación para no reintentar todos a la vez."""
    delay = min(config.RETRY_BASE_SECONDS * 2 ** (attempt - 1), config.RETRY_MAX_SECONDS)
    return delay * random.uniform(0.8, 1.2)


def deliver(delivery: ClaimedDelivery) -> SendResult:
    """Corre en un hilo. No toca la base de datos."""
    try:
        return CHANNELS[delivery.channel].send(delivery.message)
    except Exception as error:  # un canal con errores no debe detener al worker
        log.exception("El canal %s falló", delivery.channel)
        return SendResult(ok=False, error=repr(error), retryable=True)


def record(conn: psycopg.Connection, delivery: ClaimedDelivery, result: SendResult) -> None:
    if result.ok:
        repository.finish(conn, delivery, "sent", provider_message_id=result.provider_message_id)
    elif result.channel_down:
        log.error("Canal %s en pausa, revisar la clave: %s", delivery.channel, result.error)
        repository.pause_channel(conn, delivery.channel, config.PAUSE_SECONDS, result.error)
        if not repository.hold(conn, delivery, result.error):
            repository.finish(conn, delivery, "failed", detail=result.error)  # sale por su respaldo
    elif result.retryable and delivery.attempts < config.MAX_ATTEMPTS:
        repository.finish(
            conn, delivery, "pending", detail=result.error,
            retry_in=retry_delay(delivery.attempts),
        )
    else:
        repository.finish(conn, delivery, "failed", detail=result.error)


def run_once(conn: psycopg.Connection, pool: ThreadPoolExecutor) -> int:
    """Procesa un lote y devuelve cuántas filas tomó."""
    claimed = repository.claim(conn, config.WORKER_BATCH)
    disabled = repository.disabled_channels(conn) if claimed else set()
    futures = {}
    for delivery in claimed:
        # Las reglas se revisan de nuevo: pudieron cambiar desde que se encoló
        reason = policy.block_reason(delivery.channel, disabled)
        if reason:
            repository.finish(conn, delivery, "skipped", detail=reason)
        elif delivery.attempts > config.MAX_ATTEMPTS:
            # Quedó abandonada tantas veces que probablemente hace caer al worker
            repository.finish(conn, delivery, "failed", detail="abandonada demasiadas veces")
        elif limit := repository.over_daily_limit(conn, delivery.message.delivery_id):
            repository.finish(conn, delivery, "skipped", detail=f"límite diario: máximo {limit} por persona")
        else:
            futures[pool.submit(deliver, delivery)] = delivery
    for future in as_completed(futures):
        record(conn, futures[future], future.result())
    return len(claimed)


def run(until_empty: bool = False) -> None:
    with (
        psycopg.connect(config.DATABASE_URL, autocommit=True) as conn,
        ThreadPoolExecutor(config.WORKER_THREADS) as pool,
    ):
        log.info("Worker iniciado, proveedor de correo: %s", config.EMAIL_PROVIDER)
        while True:
            count = run_once(conn, pool)
            if count:
                log.info("Procesados: %d", count)
            elif until_empty:
                return
            else:
                time.sleep(1)
