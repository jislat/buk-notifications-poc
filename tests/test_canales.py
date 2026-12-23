"""Adaptadores de canal."""
from central.channels.email import build_email
from central.models import Content, Message


def test_el_correo_escapa_html():
    email = build_email(Message(7, "a@example.com", Content("<b>Hola</b>", "x & y")))
    assert "&lt;b&gt;Hola&lt;/b&gt;" in email["content"][1]["value"]
    assert email["personalizations"][0]["custom_args"] == {"delivery_id": "7"}
