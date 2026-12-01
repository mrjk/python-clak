"""Shared test fixtures."""

import logging

import pytest


def _logger_state(logger):
    return (list(logger.handlers), logger.level, logger.propagate, logger.disabled)


@pytest.fixture(autouse=True)
def _restore_logging():
    """Undo logging configuration done by a test (``LoggingOptMixin`` etc.).

    A parser with the logging mixin applies a ``dictConfig`` to the ``clak``
    loggers (``propagate=False`` plus a handler bound to the stream captured
    at that moment). Left in place it hides records from ``caplog`` in later
    tests and writes to closed streams.
    """
    names = [None] + [
        name for name in logging.Logger.manager.loggerDict if name.startswith("clak")
    ]
    saved = {name: _logger_state(logging.getLogger(name)) for name in names}
    yield
    for name in [None] + [
        n for n in logging.Logger.manager.loggerDict if n.startswith("clak")
    ]:
        logger = logging.getLogger(name)
        handlers, level, propagate, disabled = saved.get(
            name, ([], logging.NOTSET, True, False)
        )
        # Keep pytest's own capture handlers that were attached meanwhile.
        extra = [
            h for h in logger.handlers if type(h).__name__.startswith("LogCapture")
        ]
        logger.handlers[:] = handlers + [h for h in extra if h not in handlers]
        logger.setLevel(level)
        logger.propagate = propagate
        logger.disabled = disabled


@pytest.fixture(autouse=True)
def _restore_env_prefixes():
    """Keep the process-wide env prefixes from leaking between tests."""
    from clak.runtime.envvars import default_prefixes, set_default_prefixes
    from clak.runtime.settings import ClakSettings

    saved = default_prefixes()
    yield
    if default_prefixes() != saved:
        set_default_prefixes(saved)
        ClakSettings.set_current(None)
