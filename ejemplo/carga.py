"""Medición simple: python -m ejemplo.carga --calls 5000 --threads 8

Mide cuántas llamadas a send() por segundo acepta la base. No envía correos.
Deja filas en la tabla: usar una base de prueba.
"""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor

from central import Recipient, repository

from .personas import BirthNotification


def calls(start: int, count: int, run: int) -> None:
    """Una conexión por hilo, como haría el pool del monolito."""
    with repository.connect() as conn:
        conn.autocommit = True
        for number in range(start, start + count):
            person = Recipient(number, run, "Ana", {"email": "ana@example.com"})
            BirthNotification.send([person], {"year": 2026}, source="carga", conn=conn)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=5000)
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args()

    with repository.connect() as conn:
        repository.create_schema(conn)
    run = int(time.time())  # hace de empresa, para no chocar con corridas anteriores
    each = args.calls // args.threads
    started = time.perf_counter()
    with ThreadPoolExecutor(args.threads) as pool:
        for future in [pool.submit(calls, i * each, each, run) for i in range(args.threads)]:
            future.result()
    rate = each * args.threads / (time.perf_counter() - started)
    print(f"{rate:,.0f} llamadas por segundo (el enunciado pide 139 en promedio)")


if __name__ == "__main__":
    main()
