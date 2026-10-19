"""Guards and dialect fixes for the database the test run selects."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import make_url
from sqlalchemy.dialects.sqlite import DATETIME as SQLITE_DATETIME


def refuse_non_scratch_database(database_url: str) -> None:
    """The suite drops and recreates every table: on a server database it
    runs only on one whose name says it is disposable (a ``test`` word, as in
    ``family_test`` or ``familyfix_suite_test``)."""

    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        return
    if "test" not in (url.database or "").split("_"):
        raise RuntimeError(
            f"Refusing to run the tests on {url.database!r}: they drop every table. "
            "Use a scratch database with a 'test' word in its name, e.g. family_test"
        )


def store_sqlite_timestamps_like_postgresql() -> None:
    """Give SQLite's ``DateTime(timezone=True)`` PostgreSQL's ``timestamptz`` behaviour.

    SQLite keeps no offset: it writes an aware value's wall time and reads a
    naive one back. Production is PostgreSQL, which stores the instant and
    reads it back aware, and the code is written for that: on SQLite an
    aware value cannot be compared with a naive one read back (a 500). So the
    test engines write every aware value in UTC and read it back as UTC.
    """

    if getattr(SQLITE_DATETIME, "_family_tests_store_utc", False):
        return
    plain_bind = SQLITE_DATETIME.bind_processor
    plain_result = SQLITE_DATETIME.result_processor

    def bind_processor(self, dialect):
        process = plain_bind(self, dialect)
        if not self.timezone or process is None:
            return process

        def to_utc(value):
            if isinstance(value, datetime) and value.tzinfo is not None:
                value = value.astimezone(UTC)
            return process(value)

        return to_utc

    def result_processor(self, dialect, coltype):
        process = plain_result(self, dialect, coltype)
        if not self.timezone or process is None:
            return process

        def as_utc(value):
            value = process(value)
            return value.replace(tzinfo=UTC) if value is not None else None

        return as_utc

    SQLITE_DATETIME.bind_processor = bind_processor
    SQLITE_DATETIME.result_processor = result_processor
    SQLITE_DATETIME._family_tests_store_utc = True
