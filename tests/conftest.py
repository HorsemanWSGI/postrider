from email.message import EmailMessage
from unittest.mock import patch

import pytest

from postrider.maildir import LockableMaildir


@pytest.fixture
def box(tmp_path):
    return LockableMaildir(tmp_path / "box")


@pytest.fixture
def server():
    """Fake SMTP server.

    `replies` maps a "To" header to the refused recipients that sending
    returns, or to the exception it raises. By default, everything is
    accepted. `sent` lists the "To" headers of the accepted messages.
    """
    with patch("smtplib.SMTP", autospec=True) as cls:
        server = cls.return_value
        server.ehlo.return_value = (250, b"OK")
        server.has_extn.return_value = True
        server.replies = {}
        server.sent = []

        def send_message(msg):
            reply = server.replies.get(msg["To"], {})
            if isinstance(reply, Exception):
                raise reply
            server.sent.append(msg["To"])
            return reply

        server.send_message.side_effect = send_message
        yield server


@pytest.fixture
def msg():
    msg = EmailMessage()
    msg["From"] = "me@example.com"
    msg["To"] = "you@example.com"
    msg["Subject"] = "Hi"
    msg.set_content("Hello!")
    return msg
