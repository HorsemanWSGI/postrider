import smtplib
import socket
import ssl
from unittest.mock import patch

import pytest

from postrider.mailer import Courrier, SMTPConfiguration


def connect(**options):
    return Courrier(SMTPConfiguration.factory(**options)).connect()


def test_mailer(server, msg):
    config = SMTPConfiguration.factory()
    courrier = Courrier(config)

    with courrier.sender() as send:
        send(msg)

    server.send_message.assert_called_once_with(msg)


def test_certificate_is_verified(server):
    connect()
    context = server.starttls.call_args.kwargs["context"]
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_certificate_verification_can_be_disabled(server):
    connect(verify_tls=False)
    context = server.starttls.call_args.kwargs["context"]
    assert context.verify_mode == ssl.CERT_NONE


def test_login_over_tls(server):
    connect(user="me", password="secret")
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("me", "secret")


def test_credentials_are_never_sent_in_clear(server):
    server.has_extn.return_value = False
    with pytest.raises(smtplib.SMTPNotSupportedError):
        connect(user="me", password="secret")
    server.login.assert_not_called()
    server.close.assert_called_once()


def test_server_without_tls_nor_login(server):
    server.has_extn.return_value = False
    assert connect() is server
    server.starttls.assert_not_called()


def test_connection_is_closed_when_tls_fails(server):
    server.starttls.side_effect = ssl.SSLCertVerificationError("self-signed")
    with pytest.raises(ssl.SSLCertVerificationError):
        connect()
    server.close.assert_called_once()


@pytest.mark.parametrize("options, expected", [
    ({}, 600),
    ({"timeout": 30}, 30),
])
def test_timeout(options, expected):
    with patch("smtplib.SMTP", autospec=True) as cls:
        cls.return_value.ehlo.return_value = (250, b"OK")
        connect(**options)
    assert cls.call_args.kwargs["timeout"] == expected


def test_silent_server_does_not_block():
    with socket.create_server(("127.0.0.1", 0)) as silent:
        port = silent.getsockname()[1]
        with pytest.raises(smtplib.SMTPServerDisconnected):
            connect(host="127.0.0.1", port=port, timeout=0.1)


def test_connection_is_closed_with_quit(server):
    with Courrier(SMTPConfiguration.factory()).sender():
        server.quit.assert_not_called()
    server.quit.assert_called_once_with()


@pytest.mark.parametrize("error", [
    smtplib.SMTPServerDisconnected("gone"),
    smtplib.SMTPResponseException(421, b"timeout"),
    ConnectionResetError("reset"),
])
def test_failed_quit_is_ignored(server, error):
    server.quit.side_effect = error
    with Courrier(SMTPConfiguration.factory()).sender():
        pass
    server.close.assert_called_once_with()


def test_error_is_not_hidden_by_quit(server):
    server.quit.side_effect = smtplib.SMTPServerDisconnected("gone")
    with pytest.raises(ZeroDivisionError):
        with Courrier(SMTPConfiguration.factory()).sender():
            raise ZeroDivisionError
