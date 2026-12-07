import json
import logging

import pytest

from peritus import log


@pytest.fixture
def restore_logger():
    handlers, level, propagate = list(log.logger.handlers), log.logger.level, log.logger.propagate
    yield
    log.logger.handlers[:] = handlers
    log.logger.setLevel(level)
    log.logger.propagate = propagate


def test_json_lines_on_stderr(restore_logger, capsys):
    log.configure({"PERITUS_LOG_LEVEL": "info"})
    log.event("run", skill="swiss-vat", status="success", ms=1.5)
    line = json.loads(capsys.readouterr().err.strip())
    assert line["event"] == "run" and line["skill"] == "swiss-vat" and line["level"] == "info"
    assert "ts" in line


def test_text_format_and_default_level(restore_logger, capsys):
    log.configure({"PERITUS_LOG_FORMAT": "text"})
    log.event("quiet")  # INFO is below the default WARNING
    log.event("loud", level=logging.WARNING, n=2)
    assert capsys.readouterr().err.strip() == "warning loud n=2"


def test_configure_twice_keeps_one_handler(restore_logger):
    log.configure({})
    log.configure({})
    assert sum(getattr(h, "_peritus", False) for h in log.logger.handlers) == 1


@pytest.mark.parametrize("env", [{"PERITUS_LOG_LEVEL": "chatty"}, {"PERITUS_LOG_FORMAT": "xml"}])
def test_bad_settings(restore_logger, env):
    with pytest.raises(ValueError):
        log.configure(env)
