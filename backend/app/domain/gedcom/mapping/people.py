"""INDI records: names, the person's links (ASSO, FAMC) and what the import asks of a person."""

from __future__ import annotations

from app.domain import dates, names
from app.domain.gedcom.lines import Node
from app.domain.gedcom.mapping.base import MapperBase, phrase_of
from app.domain.gedcom.mapping.records import (
    _GODPARENT_WORDS,
    _PATRONYMIC,
    ALIAS_TAGS,
    BIOGRAPHY,
    CALL_NAME_TAG,
    MAX_NAMES,
    NAME_AFFIX,
    NAME_PART,
    NAME_TYPES,
    NAME_VARIANT_TAGS,
    NOTE,
    PATRONYMIC_TAGS,
    PEDIGREE,
    ROLES,
    SEX,
    ChildOf,
    EventRec,
    NameRec,
    Participant,
    PersonRec,
    raw,
)
from app.domain.people import SINGLE_EVENT_TYPES


class PeopleMapper(MapperBase):
    """People and their names."""

    # -- names -----------------------------------------------------------------------

    def name(self, node: Node, where: str) -> list[NameRec]:
        name = NameRec()
        value = node.value or ""
        given, surname, suffix = _split_name(value)
        name.given, name.surname, name.suffix = given, surname, suffix
        pieces: dict[str, list[str | None]] = {}
        variants: list[NameRec] = []
        notes: list[Node] = []
        cites: list[Node] = []
        extra_names: list[NameRec] = []
        call_names: list[Node] = []
        # Variants' ``_RUFNAME`` lines, read once their given names are final (clamped).
        pending: list[tuple[NameRec, list[Node], str]] = []
        for child in node.children:
            tag = child.tag
            if tag in NAME_PIECES:
                pieces.setdefault(tag, []).append(child.value)
            elif tag in PATRONYMIC_TAGS:
                name.patronymic = child.value
                name.orig["patr"] = tag
            elif tag == CALL_NAME_TAG:
                call_names.append(child)
            elif tag == "TYPE":
                raw_type = (child.value or "").strip()
                mapped = NAME_TYPES.get(raw_type.upper())
                if mapped is None and raw_type.upper() == "OTHER":
                    mapped = NAME_TYPES.get((phrase_of(child) or "").upper())
                name.type = mapped or "other"
                if (
                    mapped is None
                    or raw_type.upper() == "MAIDEN"
                    or raw_type != raw_type.upper()
                    and self.v7
                ):
                    name.orig["type"] = raw_type
                phrase = phrase_of(child)
                if phrase:
                    name.orig["type_phrase"] = phrase
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "SOUR":
                cites.append(child)
            elif tag == "_MARNM" and child.value:
                married = NameRec(type="married", surname=_strip_slashes(child.value))
                married.orig["from"] = "_MARNM"
                extra_names.append(married)
            elif tag in ALIAS_TAGS and child.value:
                alias_given, alias_surname, _ = _split_name(child.value)
                alias = NameRec(type="also_known_as", given=alias_given, surname=alias_surname)
                alias.orig["from"] = tag
                extra_names.append(alias)
            elif tag in NAME_VARIANT_TAGS and child.value:
                variant = NameRec(type="other")
                variant.given, variant.surname, variant.suffix = _split_name(child.value)
                variant_calls: list[Node] = []
                variant_pieces: dict[str, list[str | None]] = {}
                for part in child.children:
                    if part.tag in PIECE_FIELDS:
                        variant_pieces.setdefault(part.tag, []).append(part.value)
                    elif part.tag in PATRONYMIC_TAGS:
                        variant.patronymic = part.value
                    elif part.tag == CALL_NAME_TAG:
                        variant_calls.append(part)
                    elif part.tag in ("TYPE", "LANG"):
                        variant.orig[part.tag.lower()] = part.value
                    else:
                        self.keep(variant, part, f"{where} NAME {tag}")
                _take_pieces(variant, variant_pieces)
                variant.orig["variant"] = tag
                pending.append((variant, variant_calls, f"{where} NAME {tag}"))
                variants.append(variant)
            else:
                self.keep(name, child, f"{where} NAME")
        _take_pieces(name, pieces)
        spfx = _joined_pieces(pieces.get("SPFX", []))
        if spfx:
            name.orig["spfx"] = spfx
            if name.surname and not name.surname.startswith(spfx):
                name.surname = f"{spfx} {name.surname}"
        if name.patronymic is None:
            self._split_patronymic(name)
        elif name.given and name.given.endswith(" " + name.patronymic):
            name.given = name.given[: -len(name.patronymic) - 1].rstrip()
        name.note = self.cut(self.notes(notes), NOTE, "name note")
        self.keep_note_lines(name, notes)
        name.citations = self.citations(cites, f"{where} NAME")
        self._clamp(name)
        self._call_name(name, call_names, f"{where} NAME")
        for item in [*variants, *extra_names]:
            if item.given is None and item.orig.get("from") == "_MARNM":
                item.given = name.given
                item.patronymic = name.patronymic
            self._clamp(item)
        for variant, found, place in pending:
            self._call_name(variant, found, place)
        # Variants point back at their name by its index among the person's names.
        return [name, *variants, *extra_names]

    def _call_name(self, name: NameRec, found: list[Node], where: str) -> None:
        """The first ``_RUFNAME`` that is a word or a run of words of the (final) given
        names becomes Goes by; any other is kept raw and written back as it came."""

        for node in found:
            value = node.value
            if (
                name.call_name is None
                and value
                and not node.children
                and names.call_name_fits(name.given, value)
            ):
                name.call_name = " ".join(value.split())
            else:
                self.keep(name, node, where)

    def _split_patronymic(self, name: NameRec) -> None:
        if not name.given:
            return
        words = name.given.split()
        if len(words) >= 2 and _is_cyrillic(words[-1]) and _PATRONYMIC.search(words[-1]):
            name.patronymic = words[-1]
            name.given = " ".join(words[:-1])
            name.orig["patr"] = "given"
            self.report.warn("patronymic_split", f"{name.given} {name.patronymic}")

    def _clamp(self, name: NameRec) -> None:
        for key, limit in (
            ("given", NAME_PART),
            ("patronymic", NAME_PART),
            ("surname", NAME_PART),
            ("nickname", NAME_PART),
            ("prefix", NAME_AFFIX),
            ("suffix", NAME_AFFIX),
        ):
            setattr(name, key, self.line(getattr(name, key), limit, f"name {key}"))

    # -- records -------------------------------------------------------------------

    def person(self, node: Node) -> PersonRec:
        person = PersonRec(xref=node.xref or "", line=node.line)
        where = node.xref or f"line {node.line}"
        notes: list[Node] = []
        cites: list[Node] = []
        objes: list[Node] = []
        assos: list[Node] = []
        for child in node.children:
            tag = child.tag
            if tag == "NAME":
                person.names.extend(self.name(child, where))
            elif tag == "SEX":
                sex = SEX.get((child.value or "").strip().upper())
                if sex is None:
                    self.keep(person, child, where)
                else:
                    person.sex = sex
                    if child.children:
                        person.orig["sex"] = raw(child)
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "SOUR":
                cites.append(child)
            elif tag == "OBJE":
                objes.append(child)
            elif tag == "FAMC":
                self._child_of(person, child, where)
            elif tag == "FAMS":
                if child.pointer and child.pointer in self.index:
                    person.partner_in.append(child.pointer)
                    if child.children:
                        person.orig.setdefault("fams", {})[child.pointer] = [
                            raw(c) for c in child.children
                        ]
                else:
                    self.report.warn("broken_pointer", f"{where}: FAMS {child.value}")
            elif tag == "ASSO" and child.pointer:
                assos.append(child)
            elif tag == "_LIVING" and (child.value or "").strip().upper() in ("Y", "N"):
                person.living = (child.value or "").strip().upper() == "Y"
            else:
                event = self.event(child, where, family=False)
                if event is not None:
                    person.events.append(event)
                else:
                    self.keep(person, child, where)
        if not person.names:
            person.names.append(NameRec(type="birth"))
            person.orig["no_name"] = True
        if len(person.names) > MAX_NAMES:
            self.report.warn("too_many_names", where)
            person.names = person.names[:MAX_NAMES]
        person.biography = self.cut(self.notes(notes, BIOGRAPHY), BIOGRAPHY, "biography")
        self.keep_note_lines(person, notes)
        person.citations = self.citations(cites, where)
        person.media = self.media_refs(objes, where)
        baptism = next((event for event in person.events if event.type == "baptism"), None)
        named = {p.xref for p in baptism.participants} if baptism is not None else set()
        for asso in assos:
            self._asso(person, asso, baptism, named, where)
        return person

    def _asso(
        self,
        person: PersonRec,
        node: Node,
        baptism: EventRec | None,
        named: set[str],
        where: str,
    ) -> None:
        """An INDI-level ASSO: a godparent joins the baptism, whose participants so far are
        ``named``; any other is kept as written."""

        role_text = (node.text("RELA") or node.text("ROLE") or "").strip()
        if node.pointer not in self.index:
            self.report.warn("broken_pointer", f"{where}: ASSO {node.value}")
            return
        role = ROLES.get(role_text.upper())
        if role is None and _GODPARENT_WORDS.search(role_text):
            role = "godparent"
        if role == "godparent" and baptism is not None and node.pointer != person.xref:
            if node.pointer in named:
                # Named twice: one role there, the other line kept as written.
                self.keep(person, node, where)
                return
            named.add(node.pointer)
            rest = [c for c in node.children if c.tag not in ("RELA", "ROLE")]
            baptism.participants.append(Participant(node.pointer, "godparent"))
            baptism.orig.setdefault("indi_asso", {})[node.pointer] = raw(node)
            if rest:
                self.report.tags["ASSO"] += 1
            return
        self.keep(person, node, where)

    def _child_of(self, person: PersonRec, node: Node, where: str) -> None:
        pointer = node.pointer
        if pointer is None or self.index.get(pointer) is None:
            self.report.warn("broken_pointer", f"{where}: FAMC {node.value}")
            return
        link = ChildOf(family_xref=pointer)
        cites = []
        for child in node.children:
            if child.tag == "PEDI":
                value = (child.value or "").strip().upper()
                relation = PEDIGREE.get(value)
                if value == "OTHER":
                    # 7.0: OTHER with the words in PHRASE (``Step``, ``Unknown``).
                    relation = PEDIGREE.get((phrase_of(child) or "").upper(), "unknown")
                if phrase := phrase_of(child):
                    link.orig["pedi_phrase"] = phrase
                if relation is None:
                    self.keep(link, child, f"{where} FAMC")
                    relation = "unknown"
                link.relation1 = link.relation2 = relation
                if (child.value or "").strip().upper() not in ("BIRTH",):
                    link.orig["pedi"] = child.value
            elif child.tag in ("_FREL", "_MREL"):
                relation = PEDIGREE.get((child.value or "").strip().upper())
                if relation is None:
                    self.keep(link, child, f"{where} FAMC")
                    continue
                if child.tag == "_FREL":
                    link.relation1 = relation
                else:
                    link.relation2 = relation
                link.orig[child.tag.lower()] = child.value
            elif child.tag in ("SOUR", "_SOUR"):
                # 7.0 has no citation on FAMC: the export writes ``_SOUR``.
                cites.append(child)
            else:
                self.keep(link, child, f"{where} FAMC")
        link.citations = self.citations(cites, f"{where} FAMC")
        person.child_of.append(link)


# The pieces of a name. GEDCOM 7.0 allows several of each; they read as one, in order.
PIECE_FIELDS = {
    "GIVN": "given",
    "SURN": "surname",
    "NPFX": "prefix",
    "NSFX": "suffix",
    "NICK": "nickname",
}
NAME_PIECES = {*PIECE_FIELDS, "SPFX"}


def _joined_pieces(values: list[str | None], between: str = " ") -> str | None:
    return between.join(value for value in values if value) or None


def _take_pieces(name: NameRec, pieces: dict[str, list[str | None]]) -> None:
    for tag, values in pieces.items():
        if tag in PIECE_FIELDS:
            joined = _joined_pieces(values, ", " if tag == "NICK" else " ")
            setattr(name, PIECE_FIELDS[tag], joined)


def _split_name(value: str) -> tuple[str | None, str | None, str | None]:
    """``Given /Surname/ Suffix`` → its three parts."""

    value = " ".join(value.split())
    if "/" not in value:
        return value or None, None, None
    before, _, rest = value.partition("/")
    surname, _, after = rest.partition("/")
    before, after = before.strip(), after.strip()
    if not before and after:
        # Surname first (``/Kovács/ János``), as 5.5.1 allows: the rest is given.
        return after, surname.strip() or None, None
    return before or None, surname.strip() or None, after or None


def _strip_slashes(value: str) -> str:
    return value.replace("/", " ").strip()


def _is_cyrillic(word: str) -> bool:
    letters = [char for char in word if char.isalpha()]
    return bool(letters) and all("Ѐ" <= char <= "ӿ" for char in letters)


def living_guess(person: PersonRec, this_year: int) -> bool:
    """No death of any kind on record and no birth over 110 years ago."""

    if any(event.type in ("death", "burial", "cremation") for event in person.events):
        return False
    births = [event.date for event in person.events if event.type in ("birth", "baptism")]
    years = [value.start.year for value in births if value is not None and value.start]
    return not years or min(years) > this_year - 110


def single_conflicts(person: PersonRec) -> list[str]:
    """Once-in-a-life types with claims that cannot both be true."""

    found = []
    for event_type in SINGLE_EVENT_TYPES:
        # Two claims cannot both be true when one ends before another starts:
        # the latest start against the earliest end (linear, any count).
        lows, highs = [], []
        for event in person.events:
            if event.type == event_type and event.date and not event.date.phrase_only:
                low, high = dates.bounds(event.date)
                if low is not None:
                    lows.append(low)
                if high is not None:
                    highs.append(high)
        if lows and highs and max(lows) > min(highs):
            found.append(event_type)
    return found


def display_name(person: PersonRec) -> str:
    if not person.names:
        return person.xref
    name = person.names[0]
    text = names.full_name(name.given, name.patronymic, name.surname, name.suffix)
    return text or person.xref
