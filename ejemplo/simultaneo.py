"""Ejecuta varias llamadas a send() en el mismo instante, cada una en su hilo."""
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor

from central.models import SendSummary


def at_once(calls: Mapping[str, Callable[[], SendSummary]]) -> dict[str, SendSummary]:
    start = threading.Barrier(len(calls))

    def call(send: Callable[[], SendSummary]) -> SendSummary:
        start.wait(timeout=5)
        return send()

    with ThreadPoolExecutor(len(calls)) as pool:
        futures = {name: pool.submit(call, send) for name, send in calls.items()}
        return {name: future.result() for name, future in futures.items()}
