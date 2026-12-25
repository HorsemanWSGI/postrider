import logging
import signal
import sys
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from email import policy
from email.message import EmailMessage
from email.utils import localtime, make_msgid
from io import IOBase
from mailbox import Maildir
from pathlib import Path
from types import FrameType
from typing import Any

from minicli import cli, run

from .maildir import LockableMaildir
from .mailer import Courrier, SMTPConfiguration
from .queue import (
    FAILED_FOLDER,
    MAX_AGE,
    MAX_RETRY_DELAY,
    RETRY_DELAY,
    ProcessorThread,
)


def read_configuration(*config_files: str | Path) -> Mapping[str, Any]:
    from dynaconf import Dynaconf

    return Dynaconf(
        settings_files=config_files,
        envvar_prefix="POSTRIDER",
    )


def load_configuration(config: Path) -> Mapping[str, Any]:
    """Read the configuration file of a command, or exit with an error."""
    if not Path(config).is_file():
        sys.exit(f"{config}: no such file")
    settings = read_configuration(config)
    try:
        settings.get("smtp")  # the file is read at the first access
    except ValueError as error:
        sys.exit(f"{config}: not a valid TOML file: {error}")
    return settings


def get_section(
    config: Path, settings: Mapping[str, Any], *names: str
) -> Mapping[str, Any]:
    """Get a section of the configuration, or exit with an error."""
    section: Any = settings
    for name in names:
        section = section.get(name)
        if section is None:
            sys.exit(f"{config}: [{'.'.join(names)}] section is missing")
    return section


def get_box_path(
    config: Path, settings: Mapping[str, Any], name: str
) -> Path:
    """Get the path of a box, or exit with an error."""
    path = get_section(config, settings, "box", name).get("path")
    if path is None:
        sys.exit(f'{config}: "path" is missing in [box.{name}]')
    return Path(path).resolve()


def create_message(
    origin: str,
    targets: str | Iterable[str],
    subject: str,
    text: str,
    html: str | None = None,
    files: Mapping[str, Path | str | IOBase] | None = None,
) -> EmailMessage:
    """Create a message.

    `files` maps the name of each attachment to its path or to an open
    binary file.
    """
    if isinstance(targets, str):
        targets = [targets]

    # 7bit: encode the contents, as not every server accepts raw UTF-8.
    msg = EmailMessage(policy=policy.default.clone(cte_type="7bit"))
    msg["From"] = origin
    msg["To"] = ", ".join(targets)
    msg["Subject"] = subject
    msg["Date"] = localtime()
    # Without a usable domain, make_msgid falls back to the host name.
    domain = msg["From"].addresses[0].domain if msg["From"].addresses else ""
    msg["Message-ID"] = make_msgid(
        domain=domain if domain and domain.isascii() else None)
    msg.set_content(text)

    if html is not None:
        msg.add_alternative(html, subtype="html")

    if files:
        for name, f in files.items():
            data = f.read() if hasattr(f, "read") else Path(f).read_bytes()
            msg.add_attachment(
                data,
                maintype="application",
                subtype="octet-stream",
                filename=name,
            )

    return msg


def configure_logging(
    settings: Mapping[str, Any], debug: bool = False
) -> logging.Logger:
    if debug:
        log_level = "DEBUG"
    else:
        log_level = settings.get("logging", {}).get("level", "INFO")
    stream_handler = logging.StreamHandler(stream=sys.stdout)
    stream_handler.setLevel(log_level)
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s",
        handlers=[stream_handler],
    )
    logger = logging.getLogger("postrider")
    return logger


@contextmanager
def stop_on_signal(workers: Iterable[ProcessorThread]) -> Iterator[None]:
    """Let the workers finish their current message before stopping."""

    def stop(signum: int, frame: FrameType | None) -> None:
        # A second signal stops the program at once.
        signal.signal(signum, signal.SIG_DFL)
        for worker in workers:
            worker.stop()

    handlers = {
        signum: signal.signal(signum, stop)
        for signum in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        yield
    finally:
        for signum, handler in handlers.items():
            signal.signal(signum, handler)


@cli
def sender(config: Path, once: bool = False, debug: bool = False) -> None:
    settings = load_configuration(config)
    logger = configure_logging(settings, debug=debug)
    logger.info("Start Mail Sender")
    smtp = SMTPConfiguration.factory(**get_section(config, settings, "smtp"))
    try:
        mailer = Courrier(smtp)
    except ValueError as error:
        sys.exit(f"{config}: {error}")

    workers: dict[Path, ProcessorThread] = {}
    for name in get_section(config, settings, "box"):
        path = get_box_path(config, settings, name)
        if path in workers:
            sys.exit(f"{config}: [box.{workers[path].name}] and [box.{name}] "
                     "have the same path")
        options = get_section(config, settings, "worker", name)
        mailbox = LockableMaildir(path)
        workers[path] = ProcessorThread(
            mailer,
            mailbox,
            interval=options.get("interval", 5.0),
            max_age=options.get("max_age", MAX_AGE),
            retry_delay=options.get("retry_delay", RETRY_DELAY),
            max_retry_delay=options.get("max_retry_delay", MAX_RETRY_DELAY),
            failed_folder=options.get("failed_folder", FAILED_FOLDER),
            forever=not once,
            name=name,
        )

    with stop_on_signal(workers.values()):
        for worker in workers.values():
            worker.start()

        for worker in workers.values():
            worker.join()

    if once and any(worker.failed for worker in workers.values()):
        sys.exit(1)


@cli
def testmail(config: Path, boxname: str, recipient: str) -> None:
    settings = load_configuration(config)
    mailbox = Maildir(get_box_path(config, settings, boxname))
    msg = create_message(
        "test@test.org",
        [recipient],
        "This is a subject",
        "This is my email"
    )
    mailbox.add(msg)


def clirunner() -> None:
    run()


if __name__ == "__main__":
    run()
