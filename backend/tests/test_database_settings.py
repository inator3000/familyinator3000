"""The documented database settings: Familyinator's defaults, each overridable by its ``DB_*`` variable.

docs/reference/configuration.md and ``.env.example`` promise a pool of 5 plus 5 and
PostgreSQL timeouts of 30 s per statement and 60 s idle in a transaction;
the kit's reader (backend-kit 0.27) applies them unless the environment says
otherwise.
"""

from __future__ import annotations

import pytest

from db.session import engine_config


def test_without_settings_the_documented_defaults_apply():
    config = engine_config({})

    assert (config.pool_size, config.max_overflow) == (5, 5)
    assert config.statement_timeout_seconds == 30
    assert config.idle_in_transaction_session_timeout_seconds == 60


def test_each_variable_overrides_its_default():
    config = engine_config(
        {
            "DB_POOL_SIZE": "12",
            "DB_MAX_OVERFLOW": "0",
            "DB_STATEMENT_TIMEOUT_SECONDS": "90",
            # 0 leaves PostgreSQL's own setting.
            "DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS": "0",
        }
    )

    assert (config.pool_size, config.max_overflow) == (12, 0)
    assert config.statement_timeout_seconds == 90
    assert config.idle_in_transaction_session_timeout_seconds is None


@pytest.mark.parametrize(
    ("name", "raw"),
    [("DB_POOL_SIZE", "0"), ("DB_MAX_OVERFLOW", "-1"), ("DB_STATEMENT_TIMEOUT_SECONDS", "soon")],
)
def test_a_malformed_setting_refuses_to_start_naming_it(name, raw):
    with pytest.raises(RuntimeError, match=name):
        engine_config({name: raw})
