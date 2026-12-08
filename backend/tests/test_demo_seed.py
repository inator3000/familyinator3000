"""The demo seed's builder (``scripts/demo/build_seed.py``) on made-up
Wikidata items: what it writes of dates, names and families, and what makes
it refuse to write a seed at all."""

from __future__ import annotations

import pytest

from scripts.demo import build_seed
from scripts.demo.build_seed import Archive, N, SeedError, build_archive, date_text

JULIAN = "http://www.wikidata.org/entity/Q1985786"
GREGORIAN = "http://www.wikidata.org/entity/Q1985727"


def _time(when: str, precision: int = 11, calendar: str = GREGORIAN) -> dict:
    return {"time": f"+{when}T00:00:00Z", "precision": precision, "calendarmodel": calendar}


def _claim(value, rank: str = "normal", **qualifiers) -> dict:
    snak = {"datavalue": {"value": value}}
    return {
        "mainsnak": snak,
        "rank": rank,
        "qualifiers": {
            prop: [{"datavalue": {"value": one}} for one in values]
            for prop, values in qualifiers.items()
        },
    }


def _item(q: str, label: str, **claims) -> dict:
    return {
        "id": q,
        "lastrevid": 100 + int(q[1:]),
        "labels": {"en": {"value": label}},
        "aliases": {},
        "descriptions": {},
        "claims": {prop: list(values) for prop, values in claims.items()},
    }


class _Wikidata(build_seed.Wikidata):
    """Items from memory: nothing is fetched."""

    def __init__(self, items: dict[str, dict]) -> None:
        super().__init__(cache=None, pinned={}, refresh=False)  # type: ignore[arg-type]
        self._items = items
        for q, item in items.items():
            self.read[q] = item["lastrevid"]


def _person(q: str, label: str, born: str, died: str | None, **claims) -> dict:
    return _item(
        q,
        label,
        P21=[_claim({"id": "Q6581072"})],
        P569=[_claim(_time(born))],
        **({"P570": [_claim(_time(died))]} if died else {}),
        **claims,
    )


def _archive(**cast) -> Archive:
    return Archive(
        key="test",
        name="Test",
        lang="en",
        place_langs=("en",),
        patronymics=False,
        home=next(iter(cast)),
        cast=cast,
    )


def test_dates_keep_their_precision_calendar_and_doubt() -> None:
    assert date_text(_time("1871-02-13", calendar=JULIAN)) == "@#DJULIAN@ 13 FEB 1871"
    assert date_text(_time("1898-02-00", precision=10)) == "FEB 1898"
    assert date_text(_time("1814-00-00", precision=9)) == "1814"
    assert date_text(_time("1800-00-00", precision=8)) is None
    circa = _claim({}, P1480=[{"id": "Q5727902"}])
    assert date_text(_time("1821-00-00", precision=9), circa) == "ABT 1821"
    between = _claim({}, P1319=[_time("1880-00-00", 9)], P1326=[_time("1885-00-00", 9)])
    assert date_text(_time("1882-00-00", precision=9), between) == "BET 1880 AND 1885"


def test_a_day_in_both_calendars_is_written_as_the_julian_one() -> None:
    item = _item(
        "Q1",
        "Larysa Kosach",
        P569=[
            _claim(_time("1871-02-25")),
            _claim(_time("1871-02-13", calendar=JULIAN)),
        ],
    )
    assert build_seed.best_date(item, "P569") == "@#DJULIAN@ 13 FEB 1871"
    preferred = _item(
        "Q2",
        "x",
        P570=[
            _claim(_time("1913-07-19", calendar=JULIAN)),
            _claim(_time("1913-08-01"), "preferred"),
        ],
    )
    assert build_seed.best_date(preferred, "P570") == "1 AUG 1913"


def test_a_family_holds_the_couple_and_their_children_in_birth_order() -> None:
    items = {
        "Q1": _person(
            "Q1",
            "Anna Hall",
            "1863-03-17",
            "1892-12-07",
            P26=[_claim({"id": "Q2"}, P580=[_time("1883-12-01")])],
        ),
        "Q2": _person(
            "Q2", "Elliott Roosevelt", "1860-02-28", "1894-08-14", P26=[_claim({"id": "Q1"})]
        ),
        "Q3": _person(
            "Q3",
            "Hall Roosevelt",
            "1891-06-28",
            "1941-09-25",
            P22=[_claim({"id": "Q2"})],
            P25=[_claim({"id": "Q1"})],
        ),
        "Q4": _person(
            "Q4",
            "Eleanor Roosevelt",
            "1884-10-11",
            "1962-11-07",
            P22=[_claim({"id": "Q2"})],
            P25=[_claim({"id": "Q1"})],
        ),
    }
    items["Q2"]["claims"]["P21"] = [_claim({"id": "Q6581097"})]
    archive = _archive(
        Q4=(N(given="Eleanor", surname="Roosevelt"),),
        Q1=(N(given="Anna", surname="Hall"),),
        Q2=(N(given="Elliott", surname="Roosevelt"),),
        Q3=(N(given="Hall", surname="Roosevelt"),),
    )
    built = build_archive(_Wikidata(items), archive)
    [family] = built["families"]
    assert family["partners"] == ["Q2", "Q1"], "the husband first"
    assert family["children"] == ["Q4", "Q3"]
    assert family["events"][0]["date"] == "1 DEC 1883"


def test_a_name_wikidata_does_not_give_stops_the_build() -> None:
    items = {"Q1": _person("Q1", "Eleanor Roosevelt", "1884-10-11", "1962-11-07")}
    with pytest.raises(SeedError, match="«anna»"):
        build_archive(
            _Wikidata(items), _archive(Q1=(N(given="Anna Eleanor", surname="Roosevelt"),))
        )


def test_a_patronymic_may_come_from_the_fathers_given_name() -> None:
    items = {
        "Q1": _person("Q1", "Петро Косач", "1841-12-20", "1909-04-02"),
        "Q2": _person("Q2", "Ольга Косач", "1877-05-26", "1945-11-11", P22=[_claim({"id": "Q1"})]),
    }
    archive = _archive(
        Q2=(N(given="Ольга", patronymic="Петрівна", surname="Косач"),),
        Q1=(N(given="Петро", surname="Косач"),),
    )
    assert (
        build_archive(_Wikidata(items), archive)["people"][0]["names"][0]["patronymic"]
        == "Петрівна"
    )
    wrong = _archive(
        Q2=(N(given="Ольга", patronymic="Іванівна", surname="Косач"),),
        Q1=(N(given="Петро", surname="Косач"),),
    )
    with pytest.raises(SeedError, match="«іванівна»"):
        build_archive(_Wikidata(items), wrong)


@pytest.mark.parametrize(
    ("born", "died", "words"),
    [("1884-10-11", None, "no date of death"), ("1921-01-01", "1990-01-01", "born after 1920")],
)
def test_the_living_and_anyone_born_after_1920_stay_out(born, died, words) -> None:
    items = {"Q1": _person("Q1", "Anna Roosevelt", born, died)}
    with pytest.raises(SeedError, match=words):
        build_archive(_Wikidata(items), _archive(Q1=(N(given="Anna", surname="Roosevelt"),)))


def test_a_place_keeps_its_names_and_jurisdictions_over_time() -> None:
    def named(text: str, **when) -> dict:
        return _claim({"text": text, "language": "en"}, **when)

    items = {
        "Q1": _person(
            "Q1", "Larysa Kosach", "1871-02-25", "1913-08-01", P19=[_claim({"id": "Q10"})]
        ),
        "Q10": _item(
            "Q10",
            "Zviahel",
            P1448=[
                named("Zviahel", P580=[_time("1257-00-00", 9)], P582=[_time("1795-00-00", 9)]),
                named(
                    "Novohrad-Volynskyi",
                    P580=[_time("1795-00-00", 9)],
                    P582=[_time("2022-00-00", 9)],
                ),
                named("Zviahel", P580=[_time("2022-00-00", 9)]),
            ],
            P131=[
                _claim({"id": "Q11"}, P582=[_time("1923-00-00", 9)]),
                _claim({"id": "Q12"}, P580=[_time("2020-00-00", 9)]),
            ],
            P625=[_claim({"latitude": 50.583333, "longitude": 27.633333})],
        ),
        "Q11": _item("Q11", "Novohrad-Volynskyi Uyezd"),
        "Q12": _item("Q12", "Zviahel Raion"),
    }
    built = build_archive(_Wikidata(items), _archive(Q1=(N(given="Larysa", surname="Kosach"),)))
    places = {one["key"]: one for one in built["places"]}
    assert [(one["name"], one.get("valid")) for one in places["Q10"]["names"]] == [
        ("Zviahel", "FROM 2022"),
        ("Novohrad-Volynskyi", "FROM 1795 TO 2022"),
        ("Zviahel", "FROM 1257 TO 1795"),
    ]
    # Only what it lay in while the families lived: not the district of 2020.
    assert places["Q10"]["parents"] == [{"parent": "Q11", "valid": "TO 1923"}]
    assert places["Q11"]["type"] == "district"
    assert (places["Q10"]["latitude"], places["Q10"]["longitude"]) == (50.58333, 27.63333)


def test_a_portrait_chosen_by_hand_is_written_only_for_someone_in_the_cast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = {
        "Q1": _person(
            "Q1", "Sara Roosevelt", "1854-09-21", "1941-09-07", P18=[_claim("Sara 1932.jpg")]
        )
    }
    monkeypatch.setattr(
        build_seed, "ARCHIVES", (_archive(Q1=(N(given="Sara", surname="Roosevelt"),)),)
    )
    chosen = build_seed.Portrait("Sara 1937.jpg", "Cc-zero", "a test")
    monkeypatch.setattr(build_seed, "PORTRAITS", {"Q1": chosen})
    seed = build_seed.build(_Wikidata(items))
    assert seed["portrait_overrides"] == {"Q1": "Sara 1937.jpg"}
    assert seed["archives"][0]["people"][0]["image"] == "Sara 1932.jpg", "P18 is kept as it is"
    assert "Q1 Sara Roosevelt: Sara 1937.jpg (Cc-zero): a test." in build_seed.notice(seed)

    monkeypatch.setattr(build_seed, "PORTRAITS", {"Q2": chosen})
    with pytest.raises(SeedError, match="Q2 has a portrait chosen but is not in the cast"):
        build_seed.build(_Wikidata(items))
