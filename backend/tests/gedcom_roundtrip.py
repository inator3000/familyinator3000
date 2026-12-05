"""Round trips: an archive, its GEDCOM export, and the archive that export
imports into, compared as the export sees them.

``canonical`` describes an archive by the export's own pointers: every
person, name, family, child link, event (date, place as of its date,
coordinates), source, repository, citation, media item and link, missing
file, kept extension line and kept record, with pointers inside kept lines
resolved to the export's xrefs. Two archives that give the same description
lost nothing on the way.
"""

from __future__ import annotations

from urllib.parse import unquote
from uuid import UUID

from app.application.archive.places import record_day
from app.application.archive.store import event_date
from app.application.exports.gedcom import Exporter, load
from app.domain import dates
from app.domain.gedcom.lines import POINTER
from tests.app_http import app_request_raw
from tests.family_support import Member


async def workspace_of(member: Member) -> UUID:
    me = await member.ok("GET", "/api/auth/me")
    return UUID(me["default_workspace_id"])


async def export(member: Member, version: str = "7.0", with_media: bool = False) -> bytes:
    query = f"?version={version}" + ("&with_media=true" if with_media else "")
    status, _headers, body = await app_request_raw(
        "GET",
        "/api/export/gedcom" + query,
        headers={"authorization": f"Bearer {member.token}"},
        client_host=member.host,
    )
    assert status == 200, body[:500]
    return body


def without_header_time(text: str) -> str:
    """The file without the lines that name the moment it was written."""

    rows = text.splitlines()
    head_end = next(index for index, row in enumerate(rows) if index and row.startswith("0 "))
    head = [row for row in rows[:head_end] if not row.startswith(("1 DATE", "2 TIME"))]
    return "\n".join(head + rows[head_end:])


def _date(row) -> str | None:
    value = event_date(row)
    if value is None:
        return None
    text = dates.gedcom(value)
    # A qualified date keeps its words outside the GEDCOM value.
    if value.phrase is not None and value.start is not None and value.qualifier != "exact":
        text += f" PHRASE {value.phrase}"
    return text


def _raw(item: dict, exporter: Exporter, import_id) -> tuple:
    value = item.get("v")
    if isinstance(value, str) and POINTER.match(value):
        value = exporter.xrefs.imported.get((import_id, value), "@VOID@")
    # 7.0 writes a tag it does not allow where it stands as an extension tag.
    tag = str(item.get("t", "")).upper().lstrip("_")
    return (tag, value, tuple(_raw(child, exporter, import_id) for child in item.get("c", [])))


def _ext(exporter: Exporter, kind: str, record_id, part=None) -> tuple:
    from app.application.exports.gedcom import NO_PART

    row = exporter.snapshot.kept.get((kind, record_id, part or NO_PART))
    if row is None:
        return ()
    return tuple(_raw(item, exporter, row.import_id) for item in (row.data or {}).get("ext", []))


def _target(exporter: Exporter, link: dict) -> str | None:
    kind = link.get("target")
    if kind in ("person", "family", "source"):
        return exporter.xrefs.of.get((kind, UUID(str(link.get("id")))))
    return None


def canonical(exporter: Exporter) -> dict:
    snap = exporter.snapshot
    places = snap.places
    x = exporter.xref

    def place(place_id, text, day):
        if place_id is None or place_id not in places:
            # Words without a place: the import makes a place of them.
            return (text, None, None) if text else None
        row = places.rows[place_id]
        return (places.full_name(place_id, day), row.latitude, row.longitude)

    def citations(key) -> list:
        found = []
        for cite in snap.citations.get(key, []):
            found.append(
                (x("source", cite.source_id), cite.page, cite.quality, cite.excerpt, cite.note,
                 _ext(exporter, "citation", cite.id))
            )  # fmt: skip
        return sorted(found, key=repr)

    def media_links(kind, target_id) -> list:
        found = []
        for link in snap.links.get((kind, target_id), []):
            region = None
            if link.region_w is not None:
                media = exporter.media_by_id[link.media_id]
                region = tuple(
                    round(value * size)
                    for value, size in (
                        (link.region_x, media.width),
                        (link.region_y, media.height),
                        (link.region_w, media.width),
                        (link.region_h, media.height),
                    )
                )
            found.append(
                (x("media", link.media_id), region, link.id in snap.portrait_links,
                 _ext(exporter, "media_link", link.id))
            )  # fmt: skip
        # A file that is not in the archive shows the same way.
        for xref, crop, primary, ext in missing_by.get((kind, target_id), []):
            found.append((xref, crop, primary, ext))
        return found

    def event(row) -> tuple:
        participants = sorted(
            (
                (x("person", p.person_id) if p.person_id else x("family", p.family_id), p.role)
                for p in snap.participants.get(row.id, [])
            ),
            key=repr,
        )
        return (
            row.type, row.custom_type, _date(row),
            place(row.place_id, row.place_text, record_day(row)),
            row.description, row.note, tuple(citations(("event", row.id))),
            tuple(media_links("event", row.id)), tuple(participants),
            _ext(exporter, "event", row.id),
        )  # fmt: skip

    def events_of(column: str, owner_id) -> list:
        found = []
        for row in snap.events.values():
            principals = [
                p
                for p in snap.participants.get(row.id, [])
                if p.role == "principal" and getattr(p, column) is not None
            ]
            if principals and getattr(principals[0], column) == owner_id:
                found.append((event(row), principals[0].preferred))
        return sorted(found, key=repr)

    exporter.media_by_id = {media.id: media for media in snap.media}
    missing_by: dict = {}
    for item in snap.missing:
        for link in item.links or []:
            try:
                target = (link.get("target"), UUID(str(link.get("id"))))
            except ValueError:
                continue
            crop = link.get("crop")
            top_left = (
                (round(crop[1]), round(crop[0]), round(crop[3]), round(crop[2])) if crop else None
            )
            data = link.get("data") or {}
            ext = tuple(_raw(raw, exporter, item.import_id) for raw in data.get("ext", []))
            missing_by.setdefault(target, []).append(
                (x("missing", item.id), top_left, bool(link.get("primary")), ext)
            )
    people = {}
    for person in snap.people:
        names = [
            (n.type, n.given, n.patronymic, n.surname, n.prefix, n.suffix, n.nickname, n.note,
             tuple(citations(("name", n.id))), _ext(exporter, "name", n.id), n.call_name)
            for n in snap.names.get(person.id, [])
        ]  # fmt: skip
        people[x("person", person.id)] = {
            "sex": person.sex,
            "living": person.living_override,
            "biography": person.biography,
            "names": names,
            "events": events_of("person_id", person.id),
            "citations": citations(("person", person.id)),
            "media": media_links("person", person.id),
            "ext": _ext(exporter, "person", person.id),
        }
    families = {}
    for family in snap.families:
        families[x("family", family.id)] = {
            "partners": (
                x("person", family.partner1_id) if family.partner1_id else None,
                x("person", family.partner2_id) if family.partner2_id else None,
            ),
            "kind": family.kind,
            "note": family.note,
            "children": [
                (
                    x("person", c.child_id),
                    c.relation1,
                    c.relation2,
                    tuple(citations(("child", family.id, c.child_id))),
                    _ext(exporter, "child", c.child_id, family.id),
                )
                for c in snap.children.get(family.id, [])
            ],
            "events": events_of("family_id", family.id),
            "citations": citations(("family", family.id)),
            "media": media_links("family", family.id),
            "ext": _ext(exporter, "family", family.id),
        }
    sources = {
        x("source", s.id): (
            s.title, s.kind, s.author,
            x("repository", s.repository_id) if s.repository_id else None,
            s.call_number, _date(s), place(s.place_id, s.place_text, record_day(s)), s.url,
            s.note, tuple(media_links("source", s.id)), _ext(exporter, "source", s.id),
        )
        for s in snap.sources
    }  # fmt: skip
    repositories = {
        x("repository", r.id): (
            r.name,
            r.short_name,
            r.address,
            r.url,
            r.note,
            _ext(exporter, "repository", r.id),
        )
        for r in snap.repositories
    }
    media = {
        x("media", m.id): (
            m.kind, m.title, m.description, m.content_type, m.sha256, m.size_bytes,
            _date(m), place(m.place_id, None, None), _ext(exporter, "media", m.id),
        )
        for m in snap.media
    }  # fmt: skip
    missing = {
        x("missing", m.id): (
            unquote(m.path.replace("\\", "/").rsplit("/", 1)[-1]).casefold(),
            m.title,
            sorted(
                (
                    (
                        link.get("target"),
                        _target(exporter, link),
                        link.get("crop"),
                        bool(link.get("primary")),
                    )
                    for link in m.links or []
                ),
                key=repr,
            ),
        )
        for m in snap.missing
    }
    records = sorted(
        _raw((row.data or {}).get("raw") or {}, exporter, row.import_id) for row in snap.records
    )
    return {
        "people": people,
        "families": families,
        "sources": sources,
        "repositories": repositories,
        "media": media,
        "missing": missing,
        "records": records,
    }


async def describe(
    database, workspace_id: UUID, version: str = "7.0", with_media: bool = False
) -> tuple[dict, str]:
    """The archive's description and its export text (without the moment)."""

    from datetime import UTC, datetime

    from app.application.exports.files import exporter_for

    async with database.session_factory() as db:
        snapshot = await load(db, workspace_id)
    exporter = exporter_for(snapshot, version, with_media, datetime.now(UTC))
    text = "\n".join(exporter.text_lines())
    return canonical(exporter), without_header_time(text)


async def kovalenko_archive(member: Member) -> dict:
    """The seed family (``tests.family_support.kovalenko``) as an archive a
    user built by hand: Cyrillic names, the 1921 / 1923 birth claims, Julian
    dates, places with names and parents that changed over time, the
    repository and the eight sources S1–S8 with citations on events, a name
    and a child link, a godparent and a witness, a custom and a move event,
    a living override, a photo with a person's region and two portraits."""

    import io

    from PIL import Image

    from tests.family_support import kovalenko
    from tests.media_support import upload as upload_media

    family = await kovalenko(member)
    people = family.people

    async def event(event_type, text, keys, **fields):
        return await member.ok(
            "POST",
            "/api/events",
            {
                "type": event_type,
                "date": {"text": text} if text else None,
                "participants": [{"person_id": people[key]} for key in keys],
                **fields,
            },
        )

    # Places: what the village and its district were called when.
    def named(text, valid=None, lang=None):
        return {"name": text, "valid": {"text": valid} if valid else None, "lang": lang}

    async def new(kind, *names, parents=(), **fields):
        return await member.ok(
            "POST",
            "/api/places",
            {"type": kind, "names": list(names), "parents": list(parents), **fields},
        )

    def inside(place, valid=None):
        return {"parent_id": place["id"], "valid": {"text": valid} if valid else None}

    region = await new(
        "region", named("Poltava gubernia", "TO 1925"), named("Poltava oblast", "FROM 1937")
    )
    uyezd = await new("district", named("Myrhorod uyezd"), parents=[inside(region)])
    raion = await new("district", named("Myrhorod raion"), parents=[inside(region)])
    village = await new(
        "settlement",
        named("Sorochintsy", "TO 1918"),
        named("Velyki Sorochyntsi", "FROM 1919"),
        parents=[inside(uyezd, "TO 1923"), inside(raion, "FROM 1923")],
        latitude=50.0167,
        longitude=33.95,
    )
    church = await new("building", named("Transfiguration Church"), parents=[inside(village)])
    poltava = await new(
        "settlement",
        named("Poltava"),
        parents=[inside(region)],
        latitude=49.5883,
        longitude=34.5514,
    )
    await member.ok(
        "PATCH", f"/api/events/{family.events['mykola.birth']}", {"place_id": village["id"]}
    )
    await member.ok(
        "PATCH", f"/api/events/{family.events['petro_m.birth']}", {"place_id": poltava["id"]}
    )

    # Names: one more in Cyrillic, a religious one.
    await member.ok(
        "PATCH",
        f"/api/people/{people['oksana']}",
        {"living_override": True},
    )
    # Events: a Julian baptism with a godparent, a witness at the wedding,
    # a custom event and a move.
    baptism = await event(
        "baptism",
        "@#DJULIAN@ 3 MAY 1921",
        ["mykola"],
        place_id=church["id"],
    )
    await member.ok(
        "PATCH",
        f"/api/events/{baptism['id']}",
        {
            "participants": [
                {"person_id": people["mykola"], "role": "principal"},
                {"person_id": people["ivan_sh"], "role": "godparent"},
            ]
        },
    )
    marriage = family.events["mykola.marriage"]
    await member.ok(
        "PATCH",
        f"/api/events/{marriage}",
        {
            "participants": [
                {"family_id": family.families["mykola"], "role": "principal"},
                {"person_id": people["stepan"], "role": "witness"},
            ]
        },
    )
    await event(
        "custom", "1964", ["mykola"], custom_type="Award", description="Order of Labour Glory"
    )
    await event(
        "move", "1950", ["mykola"], place_text="Poltava", description="To the plant's house"
    )

    # The repository and sources S1–S8.
    dapo = await member.ok(
        "POST",
        "/api/repositories",
        {"name": "State Archive of Poltava Oblast", "short_name": "DAPO", "address": "Poltava"},
    )

    async def source(title, kind, **fields):
        return await member.ok("POST", "/api/sources", {"title": title, "kind": kind, **fields})

    s1 = await source(
        "Metric book, Transfiguration Church", "church_record", repository_id=dapo["id"],
        call_number="f. 1011, op. 1, spr. 2133", date={"text": "1921"},
        place_text="Velyki Sorochyntsi", note="Births 1921",
    )  # fmt: skip
    s2 = await source("Military registration card, 1945", "military_record", date={"text": "1945"})
    s3 = await source(
        "Marriage certificate, Lubny 1947", "civil_record", date={"text": "12 OCT 1947"}
    )
    await source("Letter from Hanna, spring 1947", "letter", date={"text": "(spring 1947)"})
    await source("1897 census", "census", repository_id=dapo["id"], date={"text": "1897"})
    await source("Employment record book", "civil_record", date={"text": "FROM 1952 TO 1983"})
    await source("Death certificate, Poltava 1998", "civil_record", url="https://example.org/s7")
    await source(
        "Interview with Olha", "interview", author="Olha Kovalenko", date={"text": "AUG 2026"}
    )

    async def cite(src, **fields):
        return await member.ok("POST", "/api/citations", {"source_id": src["id"], **fields})

    await cite(
        s1,
        page="ark. 45",
        quality="primary",
        excerpt="14 May born: Nikolai",
        event_id=family.events["mykola.birth"],
    )
    await cite(
        s2,
        quality="secondary",
        excerpt="Year of birth: 1923",
        event_id=family.events["mykola.birth_card"],
    )
    await cite(s3, page="No. 117", event_id=marriage)
    await cite(
        s1,
        page="ark. 45",
        note="Both parents named",
        family_id=family.families["petro_h"],
        child_id=people["mykola"],
    )
    mykola = await member.ok("GET", f"/api/people/{people['mykola']}")
    in_records = next(n for n in mykola["names"] if n["given"] == "Николай")
    await cite(s1, page="ark. 45", person_name_id=in_records["id"])

    # A wedding photo: Mykola's and Hanna's links with Hanna's region, the
    # marriage, a date and place, and both portraits.
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 800), (150, 120, 90)).save(buffer, "JPEG")
    status, photo = await upload_media(
        member, buffer.getvalue(), "wedding_1947.jpg", person_id=people["mykola"]
    )
    assert status == 201, photo
    await member.ok(
        "POST",
        f"/api/media/{photo['id']}/links",
        {"person_id": people["hanna"], "region": {"x": 0.5, "y": 0.25, "w": 0.2, "h": 0.5}},
    )
    await member.ok("POST", f"/api/media/{photo['id']}/links", {"event_id": marriage})
    await member.ok(
        "PATCH",
        f"/api/media/{photo['id']}",
        {"date": {"text": "12 OCT 1947"}, "description": "Outside the registry office"},
    )
    for key, x in (("mykola", 0.3), ("hanna", 0.55)):
        await member.ok(
            "PUT",
            f"/api/people/{people[key]}/portrait",
            {"media_id": photo["id"], "crop": {"x": x, "y": 0.25, "w": 0.15, "h": 0.225}},
        )
    return {"family": family, "photo": photo}


def differences(first, second, path: str = "", limit: int = 8) -> list[str]:
    """Where two descriptions differ: a path and both values, cut short."""

    found: list[str] = []

    def walk(a, b, here: str) -> None:
        if len(found) >= limit or a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b), key=str):
                walk(a.get(key, "<missing>"), b.get(key, "<missing>"), f"{here}.{key}")
            return
        if isinstance(a, list | tuple) and isinstance(b, list | tuple) and len(a) == len(b):
            for index, (left, right) in enumerate(zip(a, b, strict=True)):
                walk(left, right, f"{here}[{index}]")
            return
        found.append(f"{here}: {str(a)[:160]} != {str(b)[:160]}")

    walk(first, second, path)
    return found
