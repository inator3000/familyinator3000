"""A signed-in member talking to the archive through the real app, and the
fictional Kovalenko family built through the public API."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlencode
from uuid import uuid4

from inator_backend_kit import AsyncSessionBundle

from db.models import InviteCode
from tests.app_http import app_request

PASSWORD = "family-test-password-1"


@dataclass
class Member:
    token: str
    # Each member signs in from its own client: the kit counts sign-ins per peer.
    host: str
    # The browser's IANA zone, sent as X-Timezone; None sends none.
    zone: str | None = None
    # The workspace it acts in, sent as X-Workspace-ID; None sends none (one workspace).
    workspace: str | None = None

    async def call(self, method: str, path: str, payload: dict | None = None, **query):
        if query:
            path = f"{path}?{urlencode({k: v for k, v in query.items() if v is not None})}"
        return await app_request(
            method,
            path,
            payload=payload,
            headers={
                "authorization": f"Bearer {self.token}",
                **({"x-timezone": self.zone} if self.zone is not None else {}),
                **({"x-workspace-id": self.workspace} if self.workspace is not None else {}),
            },
            client_host=self.host,
        )

    async def ok(self, method: str, path: str, payload: dict | None = None, **query) -> dict:
        status, body, _cookies = await self.call(method, path, payload, **query)
        assert status < 300, (method, path, status, str(body)[:500])
        return body

    async def refused(self, method: str, path: str, payload: dict | None = None, **query) -> tuple:
        """The status, the application error code and its ``params``."""

        status, body, _cookies = await self.call(method, path, payload, **query)
        assert status >= 400, (method, path, status, str(body)[:500])
        detail = body.get("detail")
        if isinstance(detail, dict):
            return status, detail.get("code"), detail.get("params", {})
        return status, None, {}

    async def person(self, *names: dict, **fields) -> dict:
        return await self.ok("POST", "/api/people", {"names": list(names), **fields})


async def member(database: AsyncSessionBundle, label: str) -> Member:
    """A user registered through the API, so they own a personal workspace."""

    invite = f"invite-{uuid4().hex}"
    async with database.session_factory() as db:
        db.add(InviteCode(code=invite))
        await db.commit()
    host = f"{label}-{uuid4().hex[:6]}"
    status, body, _cookies = await app_request(
        "POST",
        "/api/auth/register",
        payload={
            "username": f"{label}-{uuid4().hex[:8]}",
            "password": PASSWORD,
            "invite_code": invite,
        },
        client_host=host,
    )
    assert status == 200, body
    return Member(token=body["access_token"], host=host)


def name(given=None, surname=None, patronymic=None, type="birth", **extra) -> dict:
    return {"type": type, "given": given, "patronymic": patronymic, "surname": surname, **extra}


def vital(text: str | None, place: str | None = None) -> dict:
    return {"date": {"text": text} if text else None, "place_text": place}


@dataclass
class Kovalenko:
    """Ids of the family (``people``, ``families``) and of notable events."""

    people: dict[str, str] = field(default_factory=dict)
    families: dict[str, str] = field(default_factory=dict)
    events: dict[str, str] = field(default_factory=dict)

    def __getitem__(self, key: str) -> str:
        return self.people[key]


async def kovalenko(member: Member) -> Kovalenko:
    """Andrii's family from the mock brief: four generations above him, a
    half-sister through each of two second marriages, unknown surnames."""

    family = Kovalenko()

    async def add(key, *names, sex, birth=None, death=None, **fields):
        body = await member.person(
            *names,
            sex=sex,
            birth=vital(*birth) if birth else None,
            death=vital(*death) if death else None,
            **fields,
        )
        family.people[key] = body["id"]
        if body["birth"]:
            family.events[f"{key}.birth"] = body["birth"]["event_id"]

    await add(
        "hryhorii",
        name("Hryhorii", "Kovalenko"),
        sex="male",
        birth=("ABT 1860",),
        death=("BEF 1920",),
    )
    await add("paraskeviia", name("Paraskeviia"), sex="female", birth=("ABT 1865",))
    await add("fedir", name("Fedir", "Marchenko"), sex="male", birth=("1868",), death=("1920",))
    await add("mariia", name("Mariia"), sex="female")
    await add(
        "petro_h",
        name("Petro", "Kovalenko", "Hryhorovych"),
        sex="male",
        birth=("ABT 1890", "Velyki Sorochyntsi"),
        death=("1933", "Velyki Sorochyntsi"),
    )
    await add(
        "kateryna",
        name("Kateryna", "Bondar", "Fedorivna", type="married"),
        name("Kateryna", "Marchenko", "Fedorivna"),
        sex="female",
        birth=("1895",),
        death=("1971",),
    )
    await add("stepan", name("Stepan", "Bondar"), sex="male", birth=("1898",), death=("1960",))
    await add(
        "lidiia",
        name("Lidiia", "Bondar", "Stepanivna"),
        sex="female",
        birth=("1938",),
        death=("2020", "Myrhorod"),
    )
    await add(
        "ivan_sh",
        name("Ivan", "Shevchuk", "Petrovych"),
        sex="male",
        birth=("1899", "Lubny"),
        death=("1944", "missing in action"),
    )
    await add(
        "oleksandra",
        name("Oleksandra", "Shevchuk", type="married"),
        name("Oleksandra", "Ruban"),
        sex="female",
        birth=("1903",),
        death=("1985", "Lubny"),
    )
    await add(
        "mykola",
        name("Mykola", "Kovalenko", "Petrovych"),
        name("Микола", "Коваленко", "Петрович"),
        name("Николай", "Коваленко", "Петровичъ", type="other", note="Name in records"),
        sex="male",
        birth=("14 MAY 1921", "Velyki Sorochyntsi"),
        death=("3 FEB 1998", "Poltava"),
    )
    await add(
        "hanna",
        name("Hanna", "Kovalenko", "Ivanivna", type="married"),
        name("Hanna", "Shevchuk", "Ivanivna"),
        name("Ганна", "Шевчук", "Іванівна"),
        sex="female",
        birth=("19 OCT 1926", "Lubny"),
        death=("27 JAN 2009", "Poltava"),
    )
    await add(
        "petro_m",
        name("Petro", "Kovalenko", "Mykolaiovych"),
        sex="male",
        birth=("17 JUN 1949", "Poltava"),
        death=("8 NOV 2015", "Kyiv"),
    )
    await add("olha", name("Olha", "Kovalenko", "Mykolaivna"), sex="female", birth=("1952",))
    await add("ivan_m", name("Ivan", "Kovalenko", "Mykolaiovych"), sex="male", birth=("1958",))
    await add("liudmyla", name("Liudmyla", "Sydorenko"), sex="female", birth=("1951",))
    await add("natalia", name("Natalia", "Hrytsenko", "Viktorivna"), sex="female", birth=("1966",))
    await add(
        "iryna",
        name("Iryna", "Melnyk", "Petrivna", type="married"),
        name("Iryna", "Kovalenko", "Petrivna"),
        sex="female",
        birth=("1974", "Kharkiv"),
    )
    await add(
        "andrii",
        name("Andrii", "Kovalenko", "Petrovych"),
        sex="male",
        birth=("2 MAR 1994", "Poltava"),
    )
    await add("oksana", name("Oksana", "Kovalenko", "Petrivna"), sex="female", birth=("1997",))

    async def union(key, partner1, partner2, children, kind="married"):
        body = await member.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": family[partner1] if partner1 else None,
                "partner2_id": family[partner2] if partner2 else None,
                "kind": kind,
                "children": [{"person_id": family[child]} for child in children],
            },
        )
        family.families[key] = body["id"]

    await union("hryhorii", "hryhorii", "paraskeviia", ["petro_h"])
    await union("fedir", "fedir", "mariia", ["kateryna"], kind="unknown")
    await union("petro_h", "petro_h", "kateryna", ["mykola"])
    await union("stepan", "stepan", "kateryna", ["lidiia"])
    await union("ivan_sh", "ivan_sh", "oleksandra", ["hanna"])
    await union("mykola", "mykola", "hanna", ["petro_m", "olha", "ivan_m"])
    await union("liudmyla", "petro_m", "liudmyla", ["iryna"])
    await union("natalia", "petro_m", "natalia", ["andrii", "oksana"])

    async def event(key, event_type, text, participants, **fields):
        body = await member.ok(
            "POST",
            "/api/events",
            {
                "type": event_type,
                "date": {"text": text} if text else None,
                "participants": participants,
                **fields,
            },
        )
        family.events[key] = body["id"]

    def of_family(key):
        return [{"family_id": family.families[key]}]

    def of_person(key):
        return [{"person_id": family[key]}]

    await event(
        "mykola.marriage", "marriage", "12 OCT 1947", of_family("mykola"), place_text="Lubny"
    )
    await event("stepan.marriage", "marriage", "1936", of_family("stepan"))
    await event("liudmyla.marriage", "marriage", "1972", of_family("liudmyla"))
    await event("liudmyla.divorce", "divorce", "1980", of_family("liudmyla"))
    await event("natalia.marriage", "marriage", "1989", of_family("natalia"))
    # The 1945 military registration card gives another birth year.
    await event("mykola.birth_card", "birth", "1923", of_person("mykola"), note="Military card")
    await event(
        "mykola.service",
        "military_service",
        "FROM 1941 TO 1945",
        of_person("mykola"),
        description="Red Army",
    )
    await event(
        "mykola.occupation",
        "occupation",
        "FROM 1952 TO 1983",
        of_person("mykola"),
        description="Fitter",
        place_text="Poltava locomotive repair plant",
    )
    return family


async def wider_kovalenko(alice: Member) -> Kovalenko:
    """The fixture with the relatives that tell the modes apart: Mykola's first,
    childless wife Vira, Petro's brother Vasyl with his line (cousin Taras and
    Taras's daughter Zoia), Lidiia's son Roman, Hanna's brother Pavlo, Olha's
    childless husband Serhii and Natalia's son Maksym from her first marriage."""

    family = await kovalenko(alice)

    async def add(key: str, given: str, surname: str, sex: str) -> None:
        family.people[key] = (await alice.person(name(given, surname), sex=sex))["id"]

    async def union(key: str, partner1: str | None, partner2: str | None, children=()) -> None:
        body = await alice.ok(
            "POST",
            "/api/families",
            {
                "partner1_id": family[partner1] if partner1 else None,
                "partner2_id": family[partner2] if partner2 else None,
                "children": [{"person_id": family[child]} for child in children],
            },
        )
        family.families[key] = body["id"]

    for key, given, surname, sex in (
        ("vira", "Vira", "Lysenko", "female"),
        ("vasyl", "Vasyl", "Kovalenko", "male"),
        ("motria", "Motria", "Kravets", "female"),
        ("taras", "Taras", "Kovalenko", "male"),
        ("yevheniia", "Yevheniia", "Savchenko", "female"),
        ("zoia", "Zoia", "Kovalenko", "female"),
        ("ihor", "Ihor", "Tkachenko", "male"),
        ("roman", "Roman", "Tkachenko", "male"),
        ("pavlo", "Pavlo", "Shevchuk", "male"),
        ("serhii", "Serhii", "Moroz", "male"),
        ("oleh", "Oleh", "Rudenko", "male"),
        ("maksym", "Maksym", "Rudenko", "male"),
    ):
        await add(key, given, surname, sex)
    await union("vira", "mykola", "vira")
    await alice.ok(
        "POST",
        f"/api/families/{family.families['hryhorii']}/children",
        {"person_id": family["vasyl"]},
    )
    await union("vasyl", "vasyl", "motria", ["taras"])
    await union("taras", "taras", "yevheniia", ["zoia"])
    await union("lidiia", "ihor", "lidiia", ["roman"])
    await alice.ok(
        "POST",
        f"/api/families/{family.families['ivan_sh']}/children",
        {"person_id": family["pavlo"]},
    )
    await union("olha", "serhii", "olha")
    await union("oleh", "oleh", "natalia", ["maksym"])
    return family
