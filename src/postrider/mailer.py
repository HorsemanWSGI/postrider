import logging
import smtplib
import ssl
import typing as t
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from email.message import Message


logger = logging.getLogger(__name__)

# Send a message, and return the refused recipients: address => (code, reply).
Sender = Callable[[Message], dict[str, tuple[int, bytes]]]


class SMTPConfiguration(t.NamedTuple):
    port: int = 25
    host: str = "localhost"
    user: str | None = None
    password: str | None = None
    debug: bool = False
    verify_tls: bool = True
    # RFC 5321: a server may need 10 minutes to accept a message. Giving up
    # earlier could send it twice.
    timeout: float = 600
    implicit_tls: bool = False

    @classmethod
    def factory(cls, **options: t.Any) -> t.Self:
        """Create a configuration, whatever the case of the options.

        Dynaconf keeps the upper case of an environment variable when the
        option is missing from the configuration file.
        """
        options = {name.lower(): value for name, value in options.items()}
        unknown = sorted(options.keys() - set(cls._fields))
        if unknown:
            # Only the names: a value could be a mistyped password.
            logger.warning(f'Unknown SMTP options: {", ".join(unknown)}.')
        return cls(**{
            name: value for name, value in options.items()
            if name in cls._fields
        })


class Courrier:

    def __init__(self, config: SMTPConfiguration) -> None:
        if config.user and config.password is None:
            raise ValueError("the SMTP user is set without a password")
        self.config = config

    def tls_context(self) -> ssl.SSLContext:
        context = ssl.create_default_context()
        if not self.config.verify_tls:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        return context

    def prepare(self, server: smtplib.SMTP) -> None:
        """Greet the server, then encrypt and authenticate the session."""
        server.set_debuglevel(self.config.debug)
        code, response = server.ehlo()
        if code < 200 or code >= 300:
            raise smtplib.SMTPHeloError(code, response)
        # If we can encrypt this session, do it
        encrypted = self.config.implicit_tls
        if not encrypted and server.has_extn("STARTTLS"):
            encrypted = True
            server.starttls(context=self.tls_context())
            server.ehlo()  # re-identify ourselves over TLS connection
        if self.config.user:
            if not encrypted:
                raise smtplib.SMTPNotSupportedError(
                    'The SMTP server does not support STARTTLS: '
                    'refusing to send the credentials in clear text'
                )
            assert self.config.password is not None  # see __init__
            server.login(self.config.user, self.config.password)

    def open(self) -> smtplib.SMTP:
        # A port can also be the name of a service, such as "smtp".
        address: tuple[str, t.Any] = self.config.host, str(self.config.port)
        if self.config.implicit_tls:
            return smtplib.SMTP_SSL(
                *address,
                timeout=self.config.timeout,
                context=self.tls_context(),
            )
        return smtplib.SMTP(*address, timeout=self.config.timeout)

    def connect(self) -> smtplib.SMTP:
        server = self.open()
        try:
            self.prepare(server)
        except Exception:
            server.close()
            raise
        return server

    @contextmanager
    def sender(self) -> Iterator[Sender]:
        server = self.connect()
        try:
            yield server.send_message
        finally:
            try:
                server.quit()
            except OSError:  # including SMTPException
                server.close()
