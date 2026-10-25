"""The release gate creates and drops databases, so it must refuse any server
that is not a disposable release server, before it connects to it."""

from __future__ import annotations

import psycopg2
import pytest

from scripts.postgres_release_gate import main, release_gate

RELEASE_SERVER = "postgresql+asyncpg://postgres:release-gate@127.0.0.1:5432/postgres"


def test_release_gate_accepts_the_local_release_server() -> None:
    url = release_gate({"DATABASE_URL": RELEASE_SERVER}).harness.validated_admin_url()

    assert url.host == "127.0.0.1"
    assert url.database == "postgres"


@pytest.mark.parametrize(
    "database_url",
    [
        "",
        "sqlite:///release.db",
        "postgresql://family:release-gate@127.0.0.1/postgres",
        "postgresql://postgres:not-the-gate-password@127.0.0.1/postgres",
        "postgresql://postgres:release-gate@127.0.0.1/familyinator3000",
        "postgresql://postgres:release-gate@database.example/postgres",
        "postgresql://postgres:release-gate@127.0.0.1/postgres?host=database.example",
        "postgresql://postgres:release-gate@127.0.0.1:6543/postgres",
    ],
)
def test_release_gate_refuses_non_disposable_targets_before_connecting(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def connect(*_arguments: object, **_options: object) -> None:
        raise AssertionError("the release gate connected to an unapproved server")

    monkeypatch.setattr(psycopg2, "connect", connect)

    with pytest.raises(RuntimeError, match="release|PostgreSQL|unapproved|query|DATABASE_URL"):
        main({"DATABASE_URL": database_url})


def test_release_gate_databases_are_familyinator_release_databases() -> None:
    policy = release_gate({"DATABASE_URL": RELEASE_SERVER}).harness.database_policy

    policy.validate("family_release_fresh_012345abcdef")
    policy.validate("family_release_rollback_012345abcdef")
    for unsafe in (
        "familyinator3000",
        "postgres",
        "family_release_rollback_012345abcdef_extra",
        "family_release_previous_012345abcdef",
        "movie_release_rollback_012345abcdef",
    ):
        with pytest.raises(RuntimeError, match="unsafe target"):
            policy.validate(unsafe)
