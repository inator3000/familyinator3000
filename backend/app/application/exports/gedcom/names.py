"""A person's names: the NAME lines, their pieces and variants."""

from __future__ import annotations

from app.application.exports.gedcom.base import ExporterBase
from app.application.exports.gedcom.tables import (
    NAME_TYPE_551,
    NAME_TYPE_V7,
)
from app.domain.gedcom import check, mapping
from app.domain.gedcom.output import Line
from db.models import (
    Person,
    PersonName,
)


class NameWriter(ExporterBase):
    """Names."""

    # -- names ---------------------------------------------------------------------------------

    def _name_type(self, name: PersonName, orig: dict) -> tuple[str | None, str | None]:
        written = orig.get("type")
        if written:
            mapped = mapping.NAME_TYPES.get(written.upper())
            if mapped is None and written.upper() == "OTHER":
                mapped = mapping.NAME_TYPES.get((orig.get("type_phrase") or "").upper())
            if (mapped or "other") == name.type:
                if not self.v7:
                    return written, orig.get("type_phrase")
                if written.upper() in check.ENUMS[("NAME", "TYPE")]:
                    return written.upper(), orig.get("type_phrase")
                return "OTHER", orig.get("type_phrase") or written
        if self.v7:
            if name.type == "birth":
                return None, None
            if name.type == "religious":
                return "OTHER", "Religious"
            return NAME_TYPE_V7.get(name.type, "OTHER"), None
        if name.type == "birth":
            return None, None
        return NAME_TYPE_551.get(name.type, "other"), None

    def _name_value(self, given: str | None, surname: str | None, suffix: str | None) -> str:
        parts = [given] if given else []
        if surname or suffix:
            parts.append(f"/{surname or ''}/")
        if suffix:
            parts.append(suffix)
        return " ".join(parts)

    def _pieces(self, line: Line, name: PersonName, orig: dict, given_style: bool) -> None:
        given = name.given
        if given_style and name.patronymic:
            given = f"{given} {name.patronymic}" if given else name.patronymic
        line.put("NPFX", name.prefix)
        line.put("GIVN", given)
        line.put("_RUFNAME", name.call_name)
        line.put("NICK", name.nickname)
        line.put("SPFX", orig.get("spfx"))
        line.put("SURN", name.surname)
        line.put("NSFX", name.suffix)
        if name.patronymic and not given_style:
            tag = orig.get("patr") if orig.get("patr") not in (None, "given") else "_PATR"
            line.add(tag, name.patronymic)

    def names(self, indi: Line, person: Person) -> None:
        rows = self.snapshot.names.get(person.id, [])
        if not rows:
            return
        primary: Line | None = None
        primary_name: PersonName | None = None
        for name in rows:
            kept = self._kept("name", name.id)
            orig = self.orig(kept)
            nested = primary is not None and self._nest(name, orig, primary_name)
            if nested:
                self._nested(primary, name, orig, kept)  # type: ignore[arg-type]
                continue
            given_style = orig.get("patr") == "given"
            given = name.given
            if name.patronymic:
                given = f"{given} {name.patronymic}" if given else name.patronymic
            line = indi.add("NAME", self._name_value(given, name.surname, name.suffix))
            type_value, phrase = self._name_type(name, orig)
            if type_value:
                type_line = line.add("TYPE", type_value)
                type_line.put("PHRASE" if self.v7 else "_PHRASE", phrase)
            self._pieces(line, name, orig, given_style)
            self.notes(line, name.note, kept, *self.merged_rows("name", name.id))
            self.citations(line, ("name", name.id))
            self.keep(line, kept, "NAME")
            self.keep_merged(line, "name", name.id, "NAME")
            if not orig.get("variant") and not orig.get("from"):
                primary, primary_name = line, name

    def _nest(self, name: PersonName, orig: dict, primary: PersonName | None) -> bool:
        if primary is None or name.note or self.snapshot.citations.get(("name", name.id)):
            return False
        if self.snapshot.merged_kept.get(("name", name.id)):
            return False
        if orig.get("variant"):
            return name.type == "other"
        source = orig.get("from")
        if self.v7 or source not in ("_MARNM", "_AKA", "_AKAN"):
            return False
        if name.prefix or name.suffix or name.nickname:
            return False
        if source == "_MARNM":
            return (
                name.type == "married"
                and name.given == primary.given
                and name.patronymic == primary.patronymic
                and bool(name.surname)
            )
        return name.type == "also_known_as" and not name.patronymic

    def _nested(self, line: Line, name: PersonName, orig: dict, kept) -> None:
        source = orig.get("from")
        if source == "_MARNM":
            line.add("_MARNM", name.surname)
            return
        if source in ("_AKA", "_AKAN"):
            line.add(source, self._name_value(name.given, name.surname, None))
            return
        given = name.given
        variant = orig.get("variant")
        if self.v7:
            tran = line.add("TRAN", self._name_value(given, name.surname, name.suffix))
            tran.add("LANG", orig.get("lang") or "und")
        else:
            tran = line.add(variant, self._name_value(given, name.surname, name.suffix))
            tran.put("TYPE", orig.get("type"))
        tran.put("NPFX", name.prefix)
        tran.put("GIVN", name.given)
        tran.put("_RUFNAME", name.call_name)
        tran.put("NICK", name.nickname)
        tran.put("SURN", name.surname)
        tran.put("NSFX", name.suffix)
        if name.patronymic:
            tran.add("_PATR", name.patronymic)
        if not self.v7 and orig.get("lang"):
            tran.add("LANG", orig["lang"])
        self.keep(tran, kept, "NAME_TRAN")
