"""Graph changes sent at the same time.

Each request alone is valid against the graph it reads; together they could
close a circle, give someone four birth parents or a second family for one
pair. The archive lock makes the second read the first one's result, so the
answers are the ones a client could get one after the other — never both
accepted, never a 500. PostgreSQL only: SQLite runs no concurrent writers in
production.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import make_url

from tests.databases import database_bundle
from tests.family_support import member, name

pytestmark = pytest.mark.asyncio

ROUNDS = 6


def _bundle(postgres_database: str):
    url = make_url(postgres_database).set(drivername="postgresql+asyncpg")
    return database_bundle(url.render_as_string(hide_password=False))


async def test_racing_links_never_close_a_circle(postgres_database: str) -> None:
    async with _bundle(postgres_database) as database:
        alice = await member(database, "alice")
        for round_number in range(ROUNDS):
            parent = await alice.person(name(f"Parent {round_number}"))
            child = await alice.person(name(f"Child {round_number}"))
            (first, _a, _c), (second, _b, _d) = await asyncio.gather(
                alice.call(
                    "POST",
                    "/api/families",
                    {"partner1_id": parent["id"], "children": [{"person_id": child["id"]}]},
                ),
                alice.call(
                    "POST",
                    "/api/families",
                    {"partner1_id": child["id"], "children": [{"person_id": parent["id"]}]},
                ),
            )
            assert sorted((first, second)) == [201, 422], (first, second)


async def test_racing_families_never_give_four_birth_parents(postgres_database: str) -> None:
    async with _bundle(postgres_database) as database:
        alice = await member(database, "alice")
        for round_number in range(ROUNDS):
            child = await alice.person(name(f"Child {round_number}"))
            couples = [
                [(await alice.person(name(f"{side} {round_number}")))["id"] for side in pair]
                for pair in (("A", "B"), ("C", "D"))
            ]
            answers = await asyncio.gather(
                *(
                    alice.call(
                        "POST",
                        "/api/families",
                        {
                            "partner1_id": one,
                            "partner2_id": two,
                            "children": [{"person_id": child["id"]}],
                        },
                    )
                    for one, two in couples
                )
            )
            assert sorted(status for status, _body, _c in answers) == [201, 422]


async def test_racing_partners_get_one_family(postgres_database: str) -> None:
    async with _bundle(postgres_database) as database:
        alice = await member(database, "alice")
        for round_number in range(ROUNDS):
            one = await alice.person(name(f"One {round_number}"))
            two = await alice.person(name(f"Two {round_number}"))
            answers = await asyncio.gather(
                alice.call(
                    "POST", "/api/families", {"partner1_id": one["id"], "partner2_id": two["id"]}
                ),
                alice.call(
                    "POST",
                    f"/api/people/{two['id']}/relatives",
                    {"relation": "partner", "person_id": one["id"]},
                ),
            )
            assert sorted(status for status, _body, _c in answers) == [201, 409]


async def test_two_merges_at_once_see_each_other(postgres_database: str) -> None:
    url = make_url(postgres_database).set(drivername="postgresql+asyncpg")
    async with database_bundle(url.render_as_string(hide_password=False)) as database:
        alice = await member(database, "alice")
        for round_number in range(4):
            one = await alice.person(name("Остап", f"Гончар {round_number}"))
            two = await alice.person(name("Ostap", f"Honchar {round_number}"))
            answers = await asyncio.gather(
                alice.call("POST", f"/api/people/{one['id']}/merge", {"into": two["id"]}),
                alice.call("POST", f"/api/people/{two['id']}/merge", {"into": one["id"]}),
            )
            # One merge happened; the other found its person gone, never a 500.
            assert sorted(status for status, _body, _c in answers) == [200, 404]
            (survivor,) = [body for status, body, _c in answers if status == 200]
            names = [n["display"] for n in survivor["person"]["names"]]
            assert len(names) == 2, names
