"""A large first import has PostgreSQL count its rows while it runs: until then every new
row's references are looked up as if the tables were empty, slower with each person."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.application.imports.writer import Writer
from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio

PEOPLE = 600


def _file() -> bytes:
    people = [line for n in range(PEOPLE) for line in (f"0 @I{n}@ INDI", f"1 NAME Name{n} /Test/")]
    couples = [
        line
        for n in range(0, PEOPLE, 2)
        for line in (f"0 @F{n}@ FAM", f"1 HUSB @I{n}@", f"1 WIFE @I{n + 1}@")
    ]
    return lines(*people, *couples).encode()


async def test_the_people_are_counted_before_the_families_are_written(
    api_database, stores, owner, monkeypatch
):
    if api_database.engine.dialect.name != "postgresql":
        pytest.skip("only PostgreSQL plans by counted rows")
    counted = []
    families = Writer._families

    async def looking(self, chunk):
        async with api_database.session_factory() as db:
            found = await db.execute(
                text("SELECT reltuples FROM pg_class WHERE oid = 'people'::regclass")
            )
            counted.append(found.scalar_one())
        await families(self, chunk)

    monkeypatch.setattr(Writer, "_families", looking)
    job = await imported(owner, api_database, stores, _file())

    assert job["status"] == "done"
    assert counted and counted[0] >= PEOPLE / 2
