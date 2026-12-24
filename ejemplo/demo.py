"""Recorrido de la central: python -m ejemplo.demo

Solo encola. Los envíos los hace el worker, en otro proceso.
"""
from datetime import date
from uuid import uuid4

from central import repository

from . import clima, personas
from .directorio import COMPANIES, ana, elena, luisa, mario, pedro, sofia


def main() -> None:
    today = date.today()
    with repository.connect() as conn:
        repository.create_schema(conn)
        clima.create_schema(conn)

    print("1. Cumpleaños de cinco personas")
    print("  ", personas.celebrate_birthdays([ana, pedro, luisa, mario, sofia], today))

    print("2. La misma llamada por error: no crea nada nuevo")
    print("  ", personas.celebrate_birthdays([pedro, ana], today))

    print("3. Encuesta y aviso en la misma transacción")
    with repository.connect() as conn:
        survey_id = clima.create_survey(
            conn, "Clima 2026", "2026-12-31", [ana, pedro], user="jefa@example.com", idempotency_id=uuid4()
        )
    print(f"   Encuesta {survey_id} creada con sus avisos")

    print(f"4. Cumpleaños en otra empresa, {COMPANIES[elena.company_id]}: su historial va aparte")
    print("  ", personas.celebrate_birthdays([elena], today))

    print("\nHistorial: python -m central history 1 1   (Ana)")
    print("           python -m central history 1 3   (Luisa, con reintentos)")


if __name__ == "__main__":
    main()
