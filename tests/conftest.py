import pytest
import smtplib
from email.message import EmailMessage
from unittest.mock import Mock, patch


@pytest.fixture
def server():
    with patch("smtplib.SMTP", autospec=True) as cls:
        server = cls.return_value
        server.ehlo.return_value = (250, b"OK")
        server.has_extn.return_value = True
        yield server


@pytest.fixture
def msg():
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "me@example.com", "you@example.com", "Hi"
    msg.set_content("Hello!")
    return msg
