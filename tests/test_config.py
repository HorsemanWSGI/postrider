import os
from pathlib import Path
from postrider import read_configuration
from postrider.mailer import SMTPConfiguration
from dynaconf import Dynaconf


HERE = Path(__file__).parent


def test_settings():
    settings = read_configuration(HERE / 'conf.toml')
    config = SMTPConfiguration.factory(**settings.smtp)
    assert config.port == "25"


def test_settings_envvar():
    _environ = dict(os.environ)
    try:
        os.environ['POSTRIDER_SMTP__PORT'] = "'666'"
        settings = read_configuration(HERE / 'conf.toml')
        config = SMTPConfiguration.factory(**settings.smtp)
        assert config.port == "666"
    finally:
        os.environ.clear()
        os.environ.update(_environ)


def test_envvar_missing_from_the_file(monkeypatch):
    monkeypatch.setenv('POSTRIDER_SMTP__PASSWORD', 'secret')
    monkeypatch.setenv('POSTRIDER_SMTP__VERIFY_TLS', 'false')
    settings = read_configuration(HERE / 'conf.toml')
    config = SMTPConfiguration.factory(**settings.smtp)
    assert config.password == 'secret'
    assert config.verify_tls is False


def test_defaults():
    assert SMTPConfiguration.factory() == SMTPConfiguration(
        port=25,
        host='localhost',
        user=None,
        password=None,
        debug=False,
        verify_tls=True,
        timeout=600,
    )


def test_unknown_options_are_reported(caplog):
    config = SMTPConfiguration.factory(host='smtp.test', passwrod='secret')
    assert config.host == 'smtp.test'
    assert 'passwrod' in caplog.text
    assert 'secret' not in caplog.text
