"""Datos y funciones comunes de las pruebas."""
from central import Recipient, define_notification

ANA = Recipient(1, 1, "Ana", {"email": "ana@example.com"})
PEDRO = Recipient(2, 1, "Pedro", {"email": "pedro@example.com"})
YEAR = {"year": 2026}


def rows(conn, query):
    return conn.execute(query).fetchall()


def definition(**changes):
    values = dict(key="x", team="t", category="survey", title="a", body="b", event_key="k")
    return define_notification(**{**values, **changes})
