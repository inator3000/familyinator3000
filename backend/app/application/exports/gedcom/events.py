"""Events, their roles and associations."""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from app.application.archive.places import record_day
from app.application.archive.store import event_date
from app.application.exports.gedcom.base import ExporterBase
from app.application.exports.gedcom.tables import (
    EVEN_WORDS,
    FAMILY_TAGS,
    INDIVIDUAL_TAGS,
    ROLE_V7,
    ROLE_WORDS,
)
from app.domain import event_order as event_rules
from app.domain.gedcom import check, mapping
from app.domain.gedcom.output import Line
from db.models import Event


class EventWriter(ExporterBase):
    """Events under a person or a family."""

    def _ordered(self, items: list[tuple[Event, bool]], *, life: bool) -> list[Event]:
        """Claims of one kind together, the preferred one first; the kinds by
        the order of their lead claim (a person's in a life's frame, ``life``; a
        family's chronological). Ties go by data, then by id."""

        groups: dict[tuple, list[tuple[Event, bool]]] = defaultdict(list)
        for event, preferred in items:
            groups[(event.type, (event.custom_type or "").casefold() or None)].append(
                (event, preferred)
            )

        def key(event: Event) -> tuple:
            order = event_rules.in_life if life else event_rules.chronological
            value = event_date(event)
            return (
                *order(value, event.type, event.custom_type),
                event.date_sort_key or 0,
                event.id,
            )

        ordered = []
        for group_key, members in groups.items():
            members.sort(key=lambda pair: key(pair[0]))
            lead = next((pair for pair in members if pair[1]), members[0])
            rest = [pair[0] for pair in members if pair is not lead]
            ordered.append((key(lead[0])[:-1], group_key[0], group_key[1] or "", [lead[0], *rest]))
        ordered.sort(key=lambda entry: entry[:3])
        return [event for entry in ordered for event in entry[3]]

    def _tag(self, event: Event, family: bool, orig: dict) -> str:
        table = mapping.FAMILY_EVENTS if family else mapping.INDIVIDUAL_EVENTS
        wanted = orig.get("tag")
        if wanted:
            if wanted in ("EVEN", "FACT"):
                same = event.type == "custom" or event.type in EVEN_WORDS
            elif table.get(wanted):
                same = table[wanted] == event.type
            else:
                custom = (mapping.FAMILY_CUSTOM_ONLY if family else {}).get(
                    wanted
                ) or mapping.CUSTOM_EVENTS.get(wanted)
                same = event.type == "custom" and (event.custom_type or "") == (custom or "")
            if same and (not self.v7 or check.allowed("FAM" if family else "INDI", wanted)):
                return wanted
        if event.type in EVEN_WORDS or event.type == "custom":
            return "EVEN"
        return (FAMILY_TAGS if family else INDIVIDUAL_TAGS)[event.type]

    def event(self, owner: Line, event: Event, *, family: bool, owner_id: UUID) -> None:
        kept = self._kept("event", event.id)
        orig = self.orig(kept)
        tag = self._tag(event, family, orig)
        structure = check.child_structure("FAM" if family else "INDI", tag) or (
            "FAM_EVENT" if family else "INDI_EVENT"
        )
        line = owner.add(tag)
        attribute = tag in mapping.ATTRIBUTES or tag in ("EVEN", "FACT")
        description_as_value = attribute or (
            not self.v7 and event.type == "custom" and tag in mapping.CUSTOM_EVENTS
        )
        if tag in ("EVEN", "FACT"):
            word = EVEN_WORDS.get(event.type) or event.custom_type or "Event"
            line.value = event.description
            line.add("TYPE", word)
        elif description_as_value:
            line.value = event.description
        elif event.description:
            if orig.get("desc") == "CAUS":
                line.add("CAUS", event.description)
            else:
                line.add("TYPE", event.description)
        value = event_date(event)
        if not attribute and orig.get("value"):
            if self.v7:
                line.add("_VALUE", orig["value"])
            else:
                line.value = orig["value"]
        self.date(line, value)
        date_kept = orig.get("date")
        if date_kept and line.first("DATE") is not None:
            date_line = line.first("DATE")
            for child in date_kept.get("c", []) or []:
                if child.get("t") not in ("PHRASE", "_PHRASE"):
                    date_line.children.append(  # type: ignore[union-attr]
                        self.raw(
                            child, "DATE", kept.import_id if kept else None, date_line.children
                        )  # type: ignore[union-attr]
                    )
        self.place(
            line,
            event.place_id,
            event.place_text,
            record_day(event),
            orig.get("plac"),
            import_id=kept.import_id if kept else None,
        )
        if not attribute and not line.value and (orig.get("y") or not line.children):
            # An event known to have happened, with nothing more about it.
            line.value = "Y"
        self.notes(line, event.note, kept, *self.merged_rows("event", event.id))
        self.citations(line, ("event", event.id))
        self.objects(line, "event", event.id)
        self._associations(line, event, orig, owner_id, kept)
        self.keep(line, kept, structure)
        self.keep_merged(line, "event", event.id, structure)

    def _associations(self, line: Line, event: Event, orig: dict, owner_id: UUID, kept) -> None:
        import_id = kept.import_id if kept else None
        principals = [
            row
            for row in self.snapshot.participants.get(event.id, [])
            if row.role == "principal" and row.person_id is not None
        ]
        for row in self.snapshot.participants.get(event.id, []):
            if row.person_id is None or row.person_id == owner_id:
                continue
            if row.role == "principal" and principals and principals[0].person_id == owner_id:
                self._asso(line, row.person_id, "principal", None, import_id)
                continue
            if row.role == "principal":
                continue
            if self._indi_asso(orig, row.person_id, import_id) is not None:
                continue  # written on the person, where it came from
            raw = self._asso_raw(orig.get("asso"), row.person_id, import_id)
            self._asso(line, row.person_id, row.role, raw, import_id)

    def _asso_raw(self, found: dict | None, person_id: UUID, import_id: UUID | None) -> dict | None:
        if not found or import_id is None:
            return None
        xref = self.xref("person", person_id)
        for pointer, raw in found.items():
            if self.xrefs.imported.get((import_id, pointer)) == xref:
                return raw
        return None

    def _indi_asso(self, orig: dict, person_id: UUID, import_id: UUID | None) -> dict | None:
        return self._asso_raw(orig.get("indi_asso"), person_id, import_id)

    @staticmethod
    def _role_words(role: str, raw: dict | None) -> tuple[str | None, str | None]:
        """The file's own word for the role and the phrase beside it, while the person
        still has the role they were read as."""

        found = next(
            (child for child in (raw or {}).get("c", []) if child.get("t") in ("ROLE", "RELA")),
            None,
        )
        if found is None:
            return None, None
        word = (found.get("v") or "").strip()
        phrase = next(
            (
                (part.get("v") or "").strip()
                for part in found.get("c", []) or []
                if part.get("t") in ("PHRASE", "_PHRASE")
            ),
            "",
        )
        if word.upper() == "OTHER" and phrase:
            word, phrase = phrase, ""
        if mapping.role_of(word) != role:
            return None, None
        plain = word.upper() in {"", "OTHER", ROLE_V7.get(role, ""), ROLE_WORDS[role].upper()}
        return None if plain else word, phrase or None

    def _asso(self, line: Line, person_id: UUID, role: str, raw: dict | None, import_id) -> None:
        asso = line.add("ASSO", self.xref("person", person_id), verbatim=True)
        word, phrase = self._role_words(role, raw)
        if self.v7:
            code = ROLE_V7.get(role)
            if code is not None:
                # The word it was read from, said in full: ``GODP`` + ``Godmother``.
                asso.add("ROLE", code).put("PHRASE", phrase or word)
            else:
                role_line = asso.add("ROLE", "OTHER")
                if role != "other" or word or phrase:
                    role_line.add("PHRASE", word or phrase or ROLE_WORDS[role])
        else:
            asso.add("RELA", word or ROLE_WORDS[role]).put("_PHRASE", phrase)
        if raw is not None:
            for child in raw.get("c", []) or []:
                if child.get("t") not in ("ROLE", "RELA"):
                    asso.children.append(self.raw(child, "ASSO", import_id, asso.children))
