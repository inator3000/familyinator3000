"""Events and attributes, of a person and of a family."""

from __future__ import annotations

from app.domain.gedcom.lines import Node
from app.domain.gedcom.mapping.base import (
    DATE_PHRASES,
    MapperBase,
    date_phrase,
)
from app.domain.gedcom.mapping.records import (
    _GODPARENT_WORDS,
    ATTRIBUTES,
    CUSTOM_EVENTS,
    CUSTOM_TYPE,
    EVEN_TYPES,
    FAMILY_CUSTOM_ONLY,
    FAMILY_EVENTS,
    INDIVIDUAL_EVENTS,
    NOTE,
    ROLES,
    SHORT_TEXT,
    EventRec,
    Participant,
    raw,
)


class EventMapper(MapperBase):
    """Events and attributes."""

    def event(self, node: Node, where: str, *, family: bool) -> EventRec | None:
        tag = node.tag
        table = FAMILY_EVENTS if family else INDIVIDUAL_EVENTS
        event = EventRec()
        if tag == "EVEN" or tag == "FACT":
            event.type = "custom"
            kind = self.line(node.text("TYPE"), CUSTOM_TYPE, "event type")
            event.custom_type = kind or CUSTOM_EVENTS.get(tag) or "Event"
            if kind is None:
                event.orig["no_type"] = True
            elif not family and kind.casefold() in EVEN_TYPES:
                event.type, event.custom_type = EVEN_TYPES[kind.casefold()], None
        elif table.get(tag):
            event.type = table[tag]
        elif family and tag in FAMILY_CUSTOM_ONLY:
            event.type, event.custom_type = "custom", FAMILY_CUSTOM_ONLY[tag]
        elif tag in CUSTOM_EVENTS:
            event.type, event.custom_type = "custom", CUSTOM_EVENTS[tag]
        else:
            return None
        event.orig["tag"] = tag
        value = node.value
        if value is not None and value.strip().upper() == "Y":
            event.orig["y"] = True
        elif value is not None and value.strip():
            if tag in ATTRIBUTES or tag in ("EVEN", "FACT") or event.type == "custom":
                event.description = self.cut(value, SHORT_TEXT, "event value")
            else:
                event.orig["value"] = value
        label = f"{where} {tag}"
        notes: list[Node] = []
        cites: list[Node] = []
        objes: list[Node] = []
        for child in node.children:
            if child.tag == "DATE":
                event.date, event.date_text = self.date(child, label)
                extra = [c for c in child.children if c.tag not in DATE_PHRASES]
                if (
                    extra
                    or date_phrase(child) is not None
                    and event.date
                    and event.date.phrase_only
                ):
                    event.orig["date"] = raw(child)
            elif child.tag == "PLAC":
                event.place = self.place(child)
                self.place_ext(event, child)
            elif child.tag == "TYPE" and tag in ("EVEN", "FACT"):
                continue  # read above: the custom type (or move)
            elif child.tag == "TYPE" and event.description is None and child.value:
                # GEDCOM's word or phrase that classifies the event.
                event.description = self.cut(child.value, SHORT_TEXT, "event type")
                event.orig["desc"] = "TYPE"
            elif child.tag == "_VALUE" and child.value and "value" not in event.orig:
                event.orig["value"] = child.value
            elif child.tag == "CAUS" and event.description is None:
                event.description = self.cut(child.value, SHORT_TEXT, "cause")
                event.orig["desc"] = "CAUS"
            elif child.tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif child.tag == "SOUR":
                cites.append(child)
            elif child.tag == "OBJE":
                objes.append(child)
            elif child.tag == "ASSO" and child.pointer:
                role_text = (child.text("ROLE") or child.text("RELA") or "").strip()
                role_node = child.first("ROLE")
                if role_text.upper() == "OTHER" and role_node is not None:
                    role_text = (role_node.text("PHRASE") or role_text).strip()
                role = ROLES.get(role_text.upper()) or (
                    "godparent" if _GODPARENT_WORDS.search(role_text) else "other"
                )
                event.participants.append(Participant(child.pointer, role))
                rest = [c for c in child.children if c.tag not in ("ROLE", "RELA")]
                if rest or role == "other" and role_text.upper() not in ("", "OTHER"):
                    event.orig.setdefault("asso", {})[child.pointer] = raw(child)
            else:
                self.keep(event, child, label)
        note = self.notes(notes)
        event.note = self.cut(note, NOTE, "event note")
        event.citations = self.citations(cites, label)
        event.media = self.media_refs(objes, label)
        # Read to the end: a file's events are many and most of these are empty, so those
        # share one empty tuple (``participants`` may still get godparents).
        event.ext = event.ext or ()
        event.citations = event.citations or ()
        event.media = event.media or ()
        return event
