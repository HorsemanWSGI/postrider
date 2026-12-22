import ssl

import pytest

from postrider.mailer import SMTPConfiguration, Courrier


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
    with pytest.raises(RuntimeError):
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
