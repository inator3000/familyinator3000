"""Settings → Name forms over the API: a new archive starts with the default rules; editors
add, change and remove rules (unique per name or ending, validated); viewers read them;
another archive never sees them. Try a name, the add form's chips per relation and the
person page's research hints all read the archive's own rules."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.application.name_forms import commands as name_form_commands
from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Member, member, name

pytestmark = pytest.mark.asyncio


async def _space(who: Member) -> str:
    return (await who.ok("GET", "/api/auth/me"))["default_workspace_id"]


async def test_a_new_archive_starts_with_the_default_rules(api_database):
    alice = await member(api_database, "alice")
    rules = await alice.ok("GET", "/api/name-forms")
    exact = {
        row["name"]: (row["son"], row["daughter"])
        for row in rules["patronymics"]
        if row["kind"] == "exact"
    }
    assert exact["Микола"] == ("Миколайович", "Миколаївна")
    assert exact["Ілля"] == ("Ілліч", "Іллівна")
    endings = [row["name"] for row in rules["patronymics"] if row["kind"] == "ending"]
    # Exact names first, then endings, longest first, the default ending last.
    assert rules["patronymics"][0]["kind"] == "exact"
    assert endings[-1] == "" and len(endings[0]) >= len(endings[1])
    surnames = {row["masculine"]: row["feminine"] for row in rules["surnames"]}
    assert surnames["ський"] == "ська" and surnames["ов"] == "ова"


async def test_editors_add_change_and_remove_rules(api_database):
    alice = await member(api_database, "alice")
    added = await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "exact", "name": " Остап ", "son": "Остапович", "daughter": "Остапівна"},
    )
    assert (added["name"], added["son"]) == ("Остап", "Остапович")

    # The same name, whatever its case, is refused for the same kind; an ending may share it.
    status, code, params = await alice.refused(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "exact", "name": "ОСТАП", "son": "Х", "daughter": "Х"},
    )
    assert (status, code, params["path"], params["rule_id"]) == (
        409,
        "name_form.duplicate",
        "name",
        added["id"],
    )
    await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "ending", "name": "остап", "son": "остапович", "daughter": "остапівна"},
    )

    # Renaming another rule into this one is the same refusal, and nothing changes.
    orest = await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "exact", "name": "Орест", "son": "Орестович", "daughter": "Орестівна"},
    )
    status, code, params = await alice.refused(
        "PATCH", f"/api/name-forms/patronymics/{orest['id']}", {"name": "остап"}
    )
    assert (status, code, params["path"], params["rule_id"]) == (
        409,
        "name_form.duplicate",
        "name",
        added["id"],
    )
    names = {row["name"] for row in (await alice.ok("GET", "/api/name-forms"))["patronymics"]}
    assert {"Орест", "Остап"} <= names

    changed = await alice.ok(
        "PATCH", f"/api/name-forms/patronymics/{added['id']}", {"daughter": "Остапівна-2"}
    )
    assert (changed["son"], changed["daughter"]) == ("Остапович", "Остапівна-2")
    try_it = await alice.ok("GET", "/api/name-forms/try", name="Остап")
    assert try_it["patronymic"] == {
        "son": "Остапович",
        "daughter": "Остапівна-2",
        "rule_id": added["id"],
    }

    # Making it an exact rule without a name is refused; so are empty, long or spaced forms.
    status, code, params = await alice.refused(
        "PATCH", f"/api/name-forms/patronymics/{added['id']}", {"name": ""}
    )
    assert (status, code, params["path"]) == (422, "name_form.exact_needs_name", "name")
    for body in (
        {"kind": "exact", "name": "", "son": "a", "daughter": "b"},
        {"kind": "exact", "name": "Ян", "son": "", "daughter": "b"},
        {"kind": "exact", "name": "Ян", "son": "a" * 61, "daughter": "b"},
        {"kind": "exact", "name": "Ян Петро", "son": "a", "daughter": "b"},
        {"kind": "nearly", "name": "Ян", "son": "a", "daughter": "b"},
    ):
        status, _code, _params = await alice.refused("POST", "/api/name-forms/patronymics", body)
        assert status == 422, body

    gone = await alice.ok("DELETE", f"/api/name-forms/patronymics/{added['id']}")
    assert gone == {"ok": True}
    status, code, _params = await alice.refused(
        "DELETE", f"/api/name-forms/patronymics/{added['id']}"
    )
    assert (status, code) == (404, "name_form.not_found")

    # Surnames: a masculine ending once per archive.
    surname = await alice.ok(
        "POST", "/api/name-forms/surnames", {"masculine": "ой", "feminine": "ая"}
    )
    status, code, params = await alice.refused(
        "POST", "/api/name-forms/surnames", {"masculine": "ОЙ", "feminine": "а"}
    )
    assert (status, code, params["path"]) == (409, "name_form.duplicate", "masculine")
    other = await alice.ok(
        "POST", "/api/name-forms/surnames", {"masculine": "щук", "feminine": "щучка"}
    )
    status, code, params = await alice.refused(
        "PATCH", f"/api/name-forms/surnames/{other['id']}", {"masculine": "ОЙ"}
    )
    assert (status, code, params["rule_id"]) == (409, "name_form.duplicate", surname["id"])
    await alice.ok("DELETE", f"/api/name-forms/surnames/{other['id']}")
    # A key that casefolds past the limit is refused, not cut.
    status, _code, _params = await alice.refused(
        "POST", "/api/name-forms/surnames", {"masculine": "ß" * 31, "feminine": "a"}
    )
    assert status == 422
    assert (await alice.ok("GET", "/api/name-forms/try", name="Толстой"))["surname"] == {
        "masculine": "Толстой",
        "feminine": "Толстая",
        "rule_id": surname["id"],
    }
    await alice.ok("PATCH", f"/api/name-forms/surnames/{surname['id']}", {"feminine": "а"})
    assert (await alice.ok("GET", "/api/name-forms/try", name="Толстой"))["surname"][
        "feminine"
    ] == "Толста"
    await alice.ok("DELETE", f"/api/name-forms/surnames/{surname['id']}")
    assert (await alice.ok("GET", "/api/name-forms/try", name="Толстой"))["surname"] == {
        "masculine": "Толстой",
        "feminine": "Толстой",
        "rule_id": None,
    }


async def test_a_save_racing_another_for_the_same_name_is_the_same_refusal(
    api_database, monkeypatch
):
    alice = await member(api_database, "alice")
    first = {"kind": "exact", "name": "Остап", "son": "Остапович", "daughter": "Остапівна"}
    await alice.ok("POST", "/api/name-forms/patronymics", first)

    # The other save passed its check before this one was written: the index decides.
    async def passed(*_args) -> None:
        return None

    monkeypatch.setattr(name_form_commands, "_check_patronymic", passed)
    status, code, params = await alice.refused(
        "POST", "/api/name-forms/patronymics", {**first, "name": "остап"}
    )
    assert (status, code, params) == (409, "name_form.duplicate", {"path": "name"})
    rules = (await alice.ok("GET", "/api/name-forms"))["patronymics"]
    assert [row["name"] for row in rules if row["name"].lower() == "остап"] == ["Остап"]


async def test_rules_belong_to_one_archive_and_viewers_only_read_them(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    rule = await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "exact", "name": "Остап", "son": "Остапович-а", "daughter": "Остапівна-а"},
    )
    # Bob's own archive has the defaults only, and Alice's rule is not his to touch.
    assert "Остап" not in {
        row["name"] for row in (await bob.ok("GET", "/api/name-forms"))["patronymics"]
    }
    for method in ("PATCH", "DELETE"):
        status, code, _params = await bob.refused(
            method,
            f"/api/name-forms/patronymics/{rule['id']}",
            {"son": "x"} if method == "PATCH" else None,
        )
        assert (status, code) == (404, "name_form.not_found")

    # As a viewer of Alice's archive Bob reads her rules but cannot change them.
    space = await _space(alice)
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()

    async def as_viewer(method: str, path: str, payload: dict | None = None):
        status, body, _cookies = await app_request(
            method,
            path,
            payload=payload,
            headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
            client_host=bob.host,
        )
        return status, body

    status, body = await as_viewer("GET", "/api/name-forms")
    assert status == 200
    assert "Остап" in {row["name"] for row in body["patronymics"]}
    status, _body = await as_viewer(
        "POST", "/api/name-forms/surnames", {"masculine": "ой", "feminine": "ая"}
    )
    assert status == 403
    status, _body = await as_viewer("DELETE", f"/api/name-forms/patronymics/{rule['id']}")
    assert status == 403


async def _relatives(alice: Member) -> dict:
    """Тарас Мельник (son of Олександр Мельник) and his wife Олена; Ірина Гнатюк alone with
    her daughter; Оксана Бондар with no partner."""

    ids = {}

    async def person(key, given, surname, sex, patronymic=None):
        ids[key] = (await alice.person(name(given, surname, patronymic), sex=sex))["id"]

    await person("taras", "Тарас", "Мельник", "male", "Олександрович")
    await person("olena", "Олена", "Мельник", "female", "Петрівна")
    await person("iryna", "Ірина", "Ковальська", "female", "Миколаївна")
    await person("oleksandr", "Олександр", "Мельник", "male")
    await person("sofiia", "Софія", "Ковальська", "female", "Петрівна")
    # Known only by her married name: her husband's surname is not her birth family's.
    ids["halyna"] = (await alice.person(name("Галина", "Мельник", type="married"), sex="female"))[
        "id"
    ]
    couple = await alice.ok(
        "POST", "/api/families", {"partner1_id": ids["taras"], "partner2_id": ids["olena"]}
    )
    ids["couple"] = couple["id"]
    birth = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": ids["oleksandr"], "children": [{"person_id": ids["taras"]}]},
    )
    ids["birth"] = birth["id"]
    alone = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": ids["iryna"], "children": [{"person_id": ids["sofiia"]}]},
    )
    ids["alone"] = alone["id"]
    return ids


def _hints(answer: dict, field: str) -> list[tuple]:
    return [(hint["value"], hint["sex"], hint["source"]) for hint in answer[field]]


async def test_the_add_forms_chips_come_from_the_right_relative(api_database):
    alice = await member(api_database, "alice")
    ids = await _relatives(alice)

    async def chips(person: str, relation: str, **query) -> dict:
        return await alice.ok(
            "GET", f"/api/people/{ids[person]}/name-suggestions", relation=relation, **query
        )

    # A child of Тарас and Олена: from the father, both sexes' forms.
    child = await chips("olena", "child", family_id=ids["couple"])
    assert _hints(child, "patronymic") == [
        ("Тарасович", "male", "father"),
        ("Тарасівна", "female", "father"),
    ]
    assert _hints(child, "surname") == [
        ("Мельник", "male", "father"),
        ("Мельник", "female", "father"),
    ]
    assert child["given"] == []

    # A child of Ірина alone: no patronymic, her surname in the child's form.
    alone = await chips("iryna", "child", family_id=ids["alone"])
    assert alone["patronymic"] == []
    assert _hints(alone, "surname") == [
        ("Ковальський", "male", "mother"),
        ("Ковальська", "female", "mother"),
    ]
    # Ірина and someone else: the other parent's name counts.
    other = await chips("iryna", "child", other_parent_id=ids["oleksandr"])
    assert _hints(other, "patronymic")[0] == ("Олександрович", "male", "father")

    # A father of Тарас: his given name from Тарас's patronymic, the surname Тарас's.
    father = await chips("taras", "parent")
    assert _hints(father, "given") == [("Олександр", "male", "child")]
    assert _hints(father, "surname") == [("Мельник", "male", "child")]
    assert father["patronymic"] == []
    # A father of Софія: Петрівна is Петро or Петр until the archive knows one of them.
    assert (await chips("sofiia", "parent"))["given"] == []
    await alice.person(name("Петро", "Шевчук"), sex="male")
    settled = await chips("sofiia", "parent")
    assert _hints(settled, "given") == [("Петро", "male", "child")]
    assert _hints(settled, "surname") == [("Ковальський", "male", "child")]

    # A sibling of Тарас shares Олександр: from him. Of Софія (no father recorded): her own.
    sibling = await chips("taras", "sibling")
    assert _hints(sibling, "patronymic") == [
        ("Олександрович", "male", "father"),
        ("Олександрівна", "female", "father"),
    ]
    her = await chips("sofiia", "sibling")
    assert _hints(her, "patronymic") == [
        ("Петрович", "male", "sibling"),
        ("Петрівна", "female", "sibling"),
    ]
    assert _hints(her, "surname") == [
        ("Ковальський", "male", "sibling"),
        ("Ковальська", "female", "sibling"),
    ]

    # A woman known only by her married name passes no surname on as her birth family's…
    assert (await chips("halyna", "parent"))["surname"] == []
    assert (await chips("halyna", "sibling"))["surname"] == []
    # …but a child of hers with no father takes the surname she goes by.
    lone = await alice.ok("POST", "/api/families", {"partner1_id": ids["halyna"], "children": []})
    assert _hints(await chips("halyna", "child", family_id=lone["id"]), "surname") == [
        ("Мельник", "male", "mother"),
        ("Мельник", "female", "mother"),
    ]

    # A partner's or a mother's birth surname is never guessed.
    assert await chips("taras", "partner") == {"given": [], "patronymic": [], "surname": []}

    # The archive's own rules: a new exact rule changes the chip.
    await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "exact", "name": "Тарас", "son": "Тарасович-x", "daughter": "Тарасівна-x"},
    )
    assert _hints(await chips("olena", "child", family_id=ids["couple"]), "patronymic")[0][0] == (
        "Тарасович-x"
    )


async def test_the_person_page_offers_a_missing_patronymic_and_surname_from_the_father(
    api_database,
):
    alice = await member(api_database, "alice")
    ids = await _relatives(alice)
    son = await alice.ok(
        "POST",
        f"/api/people/{ids['taras']}/relatives",
        {
            "relation": "child",
            "family_id": ids["couple"],
            "person": {"names": [name("Марко")], "sex": "male"},
        },
    )
    daughter = await alice.ok(
        "POST",
        f"/api/people/{ids['taras']}/relatives",
        {
            "relation": "child",
            "family_id": ids["couple"],
            "person": {"names": [name("Ганна", "Мельник", "Тарасівна")], "sex": "female"},
        },
    )
    page = await alice.ok("GET", f"/api/people/{son['person']['id']}")
    assert page["name_suggestions"] == {"patronymic": "Тарасович", "surname": "Мельник"}
    # A woman known only by her married name has a surname: her birth one is not guessed.
    petro = await alice.person(name("Петро", "Ковальський"), sex="male")
    await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": petro["id"], "children": [{"person_id": ids["halyna"]}]},
    )
    halyna = await alice.ok("GET", f"/api/people/{ids['halyna']}")
    assert halyna["name_suggestions"] == {"patronymic": "Петрівна", "surname": None}
    # Nothing was written.
    assert page["patronymic"] is None and page["surname"] is None
    # Someone who has both gets nothing; so does someone with no father.
    assert (await alice.ok("GET", f"/api/people/{daughter['person']['id']}"))[
        "name_suggestions"
    ] == {"patronymic": None, "surname": None}
    assert (await alice.ok("GET", f"/api/people/{ids['olena']}"))["name_suggestions"] == {
        "patronymic": None,
        "surname": None,
    }
    # An adopted son takes no hint from his adoptive father; nor does someone of unknown sex.
    adopted = await alice.ok(
        "POST",
        f"/api/people/{ids['taras']}/relatives",
        {
            "relation": "child",
            "family_id": ids["couple"],
            "child_relation": "adopted",
            "person": {"names": [name("Яким")], "sex": "male"},
        },
    )
    unknown = await alice.ok(
        "POST",
        f"/api/people/{ids['taras']}/relatives",
        {
            "relation": "child",
            "family_id": ids["couple"],
            "person": {"names": [name("Саша")], "sex": "unknown"},
        },
    )
    for child in (adopted, unknown):
        page = await alice.ok("GET", f"/api/people/{child['person']['id']}")
        assert page["name_suggestions"] == {"patronymic": None, "surname": None}


async def test_the_person_page_reads_an_unknown_sex_from_the_patronymic(api_database):
    alice = await member(api_database, "alice")
    hinted = await alice.person(name("Олеся", "Мельник", "Тарасівна"), sex="unknown")
    page = await alice.ok("GET", f"/api/people/{hinted['id']}")
    assert page["sex_hint"] == {"sex": "female", "patronymic": "Тарасівна"}
    # Never set by it.
    assert page["sex"] == "unknown"

    # The archive's own rules decide first.
    await alice.ok(
        "POST",
        "/api/name-forms/patronymics",
        {"kind": "ending", "name": "ко", "son": "ковець", "daughter": "ківна"},
    )
    son = await alice.person(name("Іван", "Мельник", "Петрунковець"), sex="unknown")
    assert (await alice.ok("GET", f"/api/people/{son['id']}"))["sex_hint"] == {
        "sex": "male",
        "patronymic": "Петрунковець",
    }

    # No hint without a telling patronymic, or once the sex is known (or "other").
    bare = await alice.person(name("Саша", "Мельник"), sex="unknown")
    known = await alice.person(name("Тарас", "Мельник", "Тарасович"), sex="male")
    other = await alice.person(name("Ярема", "Мельник", "Тарасович"), sex="other")
    for person in (bare, known, other):
        assert (await alice.ok("GET", f"/api/people/{person['id']}"))["sex_hint"] is None

    # Choosing it is the person update every edit uses; the hint then goes.
    updated = await alice.ok("PATCH", f"/api/people/{hinted['id']}", {"sex": "female"})
    assert (updated["sex"], updated["sex_hint"]) == ("female", None)

