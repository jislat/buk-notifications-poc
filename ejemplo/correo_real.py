"""Lo mismo que los botones de "Correo real" del simulador, por consola.

python -m ejemplo.correo_real tu@correo.com --caso uno | repetido | equipos
"""
import argparse
import time

from central import config, repository

from .casos import REAL_CASES, send_real


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("correo")
    parser.add_argument("--caso", choices=list(REAL_CASES), default="uno")
    args = parser.parse_args()

    print(f"Proveedor: {config.EMAIL_PROVIDER}")
    result = send_real(args.caso, args.correo)
    print("\n".join(result.lines))
    for _ in range(30):
        time.sleep(1)
        with repository.connect() as conn:
            rows = repository.history(conn, result.company_id, request_ids=result.request_ids)
        if all(row["status"] not in ("pending", "processing") or row["last_error"] for row in rows):
            break
    for row in rows:
        print(f"  {row['payload']['title']}: {row['status']}  {row['last_error'] or row['status_reason'] or ''}")
    print(f"Correos enviados: {sum(row['status'] == 'sent' for row in rows)} de {len(result.lines)} llamadas")


if __name__ == "__main__":
    main()
