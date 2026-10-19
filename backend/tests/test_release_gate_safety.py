from __future__ import annotations

import pytest

from scripts.postgres_release_gate import (
    _assert_temporary_database,
    _release_harness,
    _validated_admin_url,
)


def test_release_gate_accepts_only_disposable_local_admin_url() -> None:
    url = _validated_admin_url("postgresql+asyncpg://postgres:release-gate@127.0.0.1:5432/postgres")

    assert url.host == "127.0.0.1"
    assert url.database == "postgres"


@pytest.mark.parametrize(
    "database_url",
    [
        "sqlite:///release.db",
        "postgresql://family:release-gate@127.0.0.1/postgres",
        "postgresql://postgres:not-the-gate-password@127.0.0.1/postgres",
        "postgresql://postgres:release-gate@127.0.0.1/familyinator3000",
        "postgresql://postgres:release-gate@database.example/postgres",
        "postgresql://postgres:release-gate@127.0.0.1/postgres?host=database.example",
    ],
)
def test_release_gate_refuses_non_disposable_targets(database_url: str) -> None:
    with pytest.raises(RuntimeError, match="release|PostgreSQL|unapproved|query"):
        _validated_admin_url(database_url)


def test_release_gate_database_names_are_narrowly_scoped() -> None:
    _assert_temporary_database("family_release_rollback_012345abcdef")

    for unsafe in (
        "familyinator3000",
        "postgres",
        "family_release_rollback_012345abcdef_extra",
        "movie_release_rollback_012345abcdef",
    ):
        with pytest.raises(RuntimeError, match="unsafe target"):
            _assert_temporary_database(unsafe)


def test_release_gate_cleans_up_disposable_databases_in_reverse_order() -> None:
    created: list[str] = []
    dropped: list[str] = []

    harness = _release_harness("postgresql://postgres:release-gate@localhost/postgres")

    with harness.temporary_databases(
        ("fresh", "rollback"),
        token="012345abcdef",
        create_database=created.append,
        drop_database=dropped.append,
    ) as databases:
        assert databases == {
            "fresh": "family_release_fresh_012345abcdef",
            "rollback": "family_release_rollback_012345abcdef",
        }

    assert created == [
        "family_release_fresh_012345abcdef",
        "family_release_rollback_012345abcdef",
    ]
    assert dropped == list(reversed(created))
