import signal
from mailbox import Maildir
from unittest.mock import patch

import pytest

import postrider
from postrider import configure_logging, read_configuration, sender
from postrider.queue import FAILED_FOLDER, MAX_AGE


CONFIG = """
[smtp]
host = "127.0.0.1"

[box.mine]
path = "{path}"

[worker.mine]
{options}
"""


def write_config(tmp_path, options=""):
    config = tmp_path / "post.toml"
    config.write_text(
        CONFIG.format(path=tmp_path / "box", options=options))
    return config


@pytest.mark.parametrize("options, expected", [
    ("", {
        "interval": 5.0,
        "max_age": MAX_AGE,
        "failed_folder": FAILED_FOLDER,
        "forever": True,
    }),
    ('interval = 0.1\nmax_age = 60\nfailed_folder = "rejected"', {
        "interval": 0.1,
        "max_age": 60,
        "failed_folder": "rejected",
        "forever": True,
    }),
])
def test_worker_options(tmp_path, options, expected):
    config = write_config(tmp_path, options)
    with patch("postrider.ProcessorThread") as thread:
        sender(config)
    assert thread.call_args.kwargs == expected


def test_sender_once(tmp_path):
    config = write_config(tmp_path)
    with patch("postrider.ProcessorThread") as thread:
        thread.return_value.failed = False
        sender(config, once=True)
    assert thread.call_args.kwargs["forever"] is False


def test_sender_once_reports_a_failure(tmp_path):
    config = write_config(tmp_path)
    with patch("postrider.ProcessorThread") as thread:
        thread.return_value.failed = True
        with pytest.raises(SystemExit) as error:
            sender(config, once=True)
    assert error.value.code == 1


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_signals_stop_the_workers(tmp_path, signum):
    config = write_config(tmp_path)
    handler = signal.getsignal(signum)
    with patch("postrider.ProcessorThread") as thread:
        worker = thread.return_value
        worker.join.side_effect = lambda: signal.raise_signal(signum)
        sender(config)
    worker.stop.assert_called_once_with()
    assert signal.getsignal(signum) is handler


def test_testmail(tmp_path):
    postrider.testmail(write_config(tmp_path), "mine", "you@example.com")
    [message] = Maildir(tmp_path / "box")
    assert message["To"] == "you@example.com"


@pytest.mark.parametrize("content, debug, expected", [
    ("", False, "INFO"),
    ("[logging]", False, "INFO"),
    ('[logging]\nlevel = "WARNING"', False, "WARNING"),
    ('[logging]\nlevel = "WARNING"', True, "DEBUG"),
])
def test_logging_level(tmp_path, content, debug, expected):
    config = tmp_path / "post.toml"
    config.write_text(content)
    with patch("logging.basicConfig") as basic_config:
        configure_logging(read_configuration(config), debug=debug)
    assert basic_config.call_args.kwargs["level"] == expected


def test_logging_level_from_envvar(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTRIDER_LOGGING__LEVEL", "ERROR")
    with patch("logging.basicConfig") as basic_config:
        configure_logging(read_configuration(tmp_path / "none.toml"))
    assert basic_config.call_args.kwargs["level"] == "ERROR"
