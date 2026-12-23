"""Envía un correo de prueba: python -m ejemplo.correo_real tu@correo.com

Con EMAIL_PROVIDER=sendgrid sale de verdad. Lo despacha el worker.
"""
import argparse
import time

from central import Recipient, config, repository

from .personas import BirthNotification


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("correo")
    args = parser.parse_args()

    person_id = int(time.time())  # persona nueva en cada prueba, para no caer en la deduplicación
    person = Recipient(person_id, 1, "Jorge", {"email": args.correo})
    BirthNotification.send([person], {"year": 2026}, source="prueba-manual")
    print(f"En cola para {args.correo}, proveedor: {config.EMAIL_PROVIDER}")
    for _ in range(20):
        time.sleep(1)
        with repository.connect() as conn:
            [row] = repository.history(conn, 1, person_id)
        if row["status"] not in ("pending", "processing") or row["last_error"]:
            break
    print(f"Estado: {row['status']}  {row['last_error'] or ''}")
    print(f"Historial: python -m central history 1 {person_id}")


if __name__ == "__main__":
    main()
