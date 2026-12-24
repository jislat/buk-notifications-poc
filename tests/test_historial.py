"""Auditoría por persona."""
from uuid import uuid4

from ayuda import ANA, YEAR
from central import repository
from ejemplo.personas import BirthNotification


def test_historial_responde_quien_cuando_y_como(conn, work):
    BirthNotification.send([ANA], YEAR, source="personas", triggered_by="tarea", conn=conn, idempotency_id=uuid4())
    work()
    [row] = repository.history(conn, company_id=1, recipient_id=1)
    assert (row["channel"], row["address"], row["status"]) == ("email", "ana@example.com", "sent")
    assert (row["source"], row["triggered_by"]) == ("personas", "tarea")
    assert row["payload"]["title"] == "¡Feliz cumpleaños, Ana!"
    assert [e["event"] for e in row["events"]] == ["queued", "sent"]
