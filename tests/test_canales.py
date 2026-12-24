"""Adaptadores de canal."""
import pytest

from central.channels import Channel
from central.channels.email import build_email
from central.models import Content, Message


def test_el_correo_escapa_html():
    email = build_email(Message(7, "a@example.com", Content("<b>Hola</b>", "x & y")))
    assert "&lt;b&gt;Hola&lt;/b&gt;" in email["content"][1]["value"]
    assert email["personalizations"][0]["custom_args"] == {"delivery_id": "7"}


def test_un_canal_sin_send_falla_al_cargar():
    class IncompleteChannel(Channel):
        key = "incompleto"

    with pytest.raises(TypeError, match="send"):
        IncompleteChannel()  # type: ignore[abstract]
