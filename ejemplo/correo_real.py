"""Prueba con correos reales: python -m ejemplo.correo_real tu@correo.com --caso equipos

uno:      un aviso, un correo.
repetido: la misma llamada dos veces en el mismo instante. Llega 1 correo.
equipos:  dos equipos escriben a la vez y la empresa permite 1 aviso al día. Llega 1 correo.

Con EMAIL_PROVIDER=sendgrid salen de verdad. Los despacha el worker.
"""
import argparse
import time
from datetime import date

from central import Recipient, config, repository

from .directorio import COMPANIES, LIMITS
from .otros_equipos import BenefitNotification, VacationNotification
from .personas import celebrate_birthdays
from .simultaneo import at_once

COMPANY = 4  # permite 1 aviso al día por persona


def main() -> None:
    parser = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter, description=__doc__)
    parser.add_argument("correo")
    parser.add_argument("--caso", choices=["uno", "repetido", "equipos"], default="uno")
    args = parser.parse_args()

    with repository.connect() as conn:
        repository.set_daily_limit(conn, COMPANY, LIMITS[COMPANY])
    # Persona nueva en cada prueba, para no caer en la deduplicación ni en el límite
    person = Recipient(int(time.time()), COMPANY, "Jorge", {"email": args.correo})
    today = date.today()
    calls = {
        "uno": {"Personas": lambda: celebrate_birthdays([person], today)},
        "repetido": {
            "Personas, servidor A": lambda: celebrate_birthdays([person], today),
            "Personas, servidor B": lambda: celebrate_birthdays([person], today),
        },
        "equipos": {
            "Beneficios": lambda: BenefitNotification.send(
                [person], {"benefit": "Gimnasio"}, source="beneficios"),
            "Vacaciones": lambda: VacationNotification.send(
                [person], {"days": 5, "year": today.year}, source="vacaciones"),
        },
    }[args.caso]

    print(f"{len(calls)} llamadas a la vez para {args.correo}, proveedor: {config.EMAIL_PROVIDER}")
    for name, summary in at_once(calls).items():
        print(f"  {name}: {summary.created} nueva, {summary.duplicates} repetida")

    for _ in range(30):
        time.sleep(1)
        with repository.connect() as conn:
            rows = repository.history(conn, COMPANY, person.id)
        if all(row["status"] not in ("pending", "processing") or row["last_error"] for row in rows):
            break
    for row in rows:
        detail = row["last_error"] or row["status_reason"] or ""
        print(f"  {row['payload']['title']}: {row['status']}  {detail}")
    print(f"Correos enviados: {sum(row['status'] == 'sent' for row in rows)} de {len(calls)} llamadas")
    print(f"Historial de {COMPANIES[COMPANY]}: python -m ejemplo history {COMPANY} {person.id}")


if __name__ == "__main__":
    main()
