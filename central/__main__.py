"""Consola: python -m central init-db | worker | history | channel | limit | web"""
import argparse
import logging

from . import repository, web, worker
from .channels import CHANNELS


def print_history(company_id: int, recipient_id: int) -> None:
    with repository.connect() as conn:
        rows = repository.history(conn, company_id, recipient_id)
    if not rows:
        print("Sin notificaciones")
    for row in rows:
        print(f"\n{row['type_key']} ({row['event_key'] or 'sin datos'}) por {row['channel']} a {row['address']}")
        print(f"  Estado:    {row['status']} {row['status_reason'] or ''}")
        print(f"  Contenido: {row['payload']['title']}")
        print(f"  Origen:    {row['source'] or '-'}, por {row['triggered_by'] or '-'}")
        for event in row["events"] or []:
            print(f"    {event['at']}  {event['event']}  {event['detail'] or ''}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="central")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="crea las tablas")
    worker_parser = commands.add_parser("worker", help="procesa la cola")
    worker_parser.add_argument("--until-empty", action="store_true", help="termina al vaciar la cola")
    history_parser = commands.add_parser("history", help="auditoría de una persona")
    history_parser.add_argument("company_id", type=int)
    history_parser.add_argument("recipient_id", type=int)
    channel_parser = commands.add_parser("channel", help="enciende o apaga un canal")
    channel_parser.add_argument("key", choices=sorted(CHANNELS))
    channel_parser.add_argument("state", choices=["on", "off"])
    limit_parser = commands.add_parser("limit", help="máximo de avisos al día por persona")
    limit_parser.add_argument("company_id", type=int)
    limit_parser.add_argument("maximum", type=int, help="0 quita el límite")
    web_parser = commands.add_parser("web", help="historial en el navegador")
    web_parser.add_argument("--host", default="127.0.0.1")
    web_parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.command == "init-db":
        with repository.connect() as conn:
            repository.create_schema(conn)
        print("Tablas listas")
    elif args.command == "worker":
        worker.run(until_empty=args.until_empty)
    elif args.command == "channel":
        with repository.connect() as conn:
            repository.set_channel(conn, args.key, args.state == "on")
        print(f"Canal {args.key}: {'encendido' if args.state == 'on' else 'apagado'}")
    elif args.command == "limit":
        with repository.connect() as conn:
            repository.set_daily_limit(conn, args.company_id, args.maximum or None)
        print(f"Empresa {args.company_id}: {args.maximum or 'sin límite'}")
    elif args.command == "web":
        web.run(args.host, args.port)
    else:
        print_history(args.company_id, args.recipient_id)


if __name__ == "__main__":
    main()
