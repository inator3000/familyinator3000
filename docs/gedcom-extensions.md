# GEDCOM 7.0 extension tags

Familyinator3000's GEDCOM 7.0 export documents the extension tags it writes
itself in `HEAD.SCHMA`, each with the URI of its section below
(`…/docs/gedcom-extensions.md#_stat`). The importer reads them back. A line an
import kept from another program's file is written back with its own tag and
stays undocumented. The 5.5.1 export uses the same tags without a schema.

## _ABBR
Under `REPO`: the repository's short name.

## _DATE
Under a media `OBJE` record: when the photo or document was made, a GEDCOM
date (`PHRASE` allowed).

## _FREL
Under `INDI.FAMC`: the child's relation to the family's first partner
(`Birth`, `Adopted`, `Foster` or `Unknown`), written with
`_MREL` when the two partners' relations differ (`PEDI` cannot say that).

## _KIND
Under a media `OBJE` record: `photo`, `scan` or `document`.

## _LIVING
Under `INDI`: `Y` or `N`, the user's own answer to "is this person living",
which overrides the rule that guesses it from dates.

## _MILT
An individual event: military service (date, place, `TYPE` like any event).

## _MREL
Under `INDI.FAMC`: the child's relation to the family's second partner; see
`_FREL`.

## _PATR
Under `NAME` and `NAME.TRAN`: the patronymic ("Петрович"), a name part GEDCOM
has no tag for.

## _PLAC
Under a media `OBJE` record: where the photo or document was made, a `PLAC`
structure.

## _PRIM
Under a person's `OBJE` link: `Y` on the photo that is the person's portrait.

## _RUFNAME
Under `NAME` and `NAME.TRAN`: the name the person goes by ("Woodrow" of
`GIVN Thomas Woodrow`), one word or a run of words of the given names; Gramps
and German programs (Rufname) use the same tag.

## _SEPR
A family event: the partners separated (date, place like any event).

## _SOUR
Under `INDI.FAMC`: a citation of the child link itself (the `SOURCE_CITATION`
structure), where 7.0 allows none.

## _STAT
Under `FAM`: `MARRIED` (married without a marriage event in the file) or
`NOT MARRIED` (partners who never married); absent when the events say it.

## _TYPE
Under `SOUR`: what kind of source it is: `church_record`, `civil_record`,
`census`, `military_record`, `letter`, `interview`, `photo`, `newspaper`,
`book`, `website`.

## _URL
Under `SOUR`: the source's web address.

## _VALUE
Under an individual or family event: the text an imported 5.5.1 file had as
the event's value (7.0 allows only `Y` there).
