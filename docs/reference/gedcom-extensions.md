# GEDCOM extensions

GEDCOM has no tag for a few things Familyinator keeps, such as a patronymic or
"Goes by". The export writes those with extension tags of its own, listed
here, and the import reads them back.

| | |
| --- | --- |
| **GEDCOM 7.0** | `HEAD.SCHMA` declares every extension tag the export writes itself, each with the address of its section below, such as `…/reference/gedcom-extensions#_stat` |
| **GEDCOM 5.5.1** | The same tags, without a schema |
| **Files exported before** | Named the same sections at the project's former address. Familyinator imports them exactly as before |
| **Lines kept from an import** | A line another program wrote, which Familyinator has no field for, is written back with its own tag where it came from, and is not declared here |

See [Export](../guides/export) and [Import a GEDCOM file](../guides/import-gedcom).

## The tags

| Tag | Where | What |
| --- | --- | --- |
| [`_ABBR`](#_abbr) | `REPO` | A repository's short name |
| [`_DATE`](#_date) | media `OBJE` | When the photo or document was made |
| [`_FREL`](#_frel) | `INDI.FAMC` | The child's relation to the first partner |
| [`_KIND`](#_kind) | media `OBJE` | Photo, scan or document |
| [`_LIVING`](#_living) | `INDI` | Your own answer to "is this person living" |
| [`_MILT`](#_milt) | `INDI` | Military service |
| [`_MREL`](#_mrel) | `INDI.FAMC` | The child's relation to the second partner |
| [`_PATR`](#_patr) | `NAME`, `NAME.TRAN` | The patronymic |
| [`_PLAC`](#_plac) | media `OBJE` | Where the photo or document was made |
| [`_PRIM`](#_prim) | a person's `OBJE` link | The portrait |
| [`_RUFNAME`](#_rufname) | `NAME`, `NAME.TRAN` | The name the person goes by |
| [`_SEPR`](#_sepr) | `FAM` | The partners separated |
| [`_SOUR`](#_sour) | `INDI.FAMC` | A citation of the child link |
| [`_STAT`](#_stat) | `FAM` | Married, or never married |
| [`_TYPE`](#_type) | `SOUR` | The kind of source |
| [`_URL`](#_url) | `SOUR` | The source's web address |
| [`_VALUE`](#_value) | an event | A 5.5.1 event's value text |

## _ABBR {#_abbr}
Under `REPO`: the repository's short name.

## _DATE {#_date}
Under a media `OBJE` record: when the photo or document was made, a GEDCOM
date (`PHRASE` allowed).

## _FREL {#_frel}
Under `INDI.FAMC`: the child's relation to the family's first partner
(`Birth`, `Adopted`, `Foster` or `Unknown`), written with
`_MREL` when the two partners' relations differ (`PEDI` cannot say that).

## _KIND {#_kind}
Under a media `OBJE` record: `photo`, `scan` or `document`.

## _LIVING {#_living}
Under `INDI`: `Y` or `N`, the user's own answer to "is this person living",
which overrides the rule that guesses it from dates.

## _MILT {#_milt}
An individual event: military service (date, place, `TYPE` like any event).

## _MREL {#_mrel}
Under `INDI.FAMC`: the child's relation to the family's second partner; see
`_FREL`.

## _PATR {#_patr}
Under `NAME` and `NAME.TRAN`: the patronymic ("Петрович"), a name part GEDCOM
has no tag for.

## _PLAC {#_plac}
Under a media `OBJE` record: where the photo or document was made, a `PLAC`
structure.

## _PRIM {#_prim}
Under a person's `OBJE` link: `Y` on the photo that is the person's portrait.

## _RUFNAME {#_rufname}
Under `NAME` and `NAME.TRAN`: the name the person goes by ("Woodrow" of
`GIVN Thomas Woodrow`), one word or a run of words of the given names; Gramps
and German programs (Rufname) use the same tag.

## _SEPR {#_sepr}
A family event: the partners separated (date, place like any event).

## _SOUR {#_sour}
Under `INDI.FAMC`: a citation of the child link itself (the `SOURCE_CITATION`
structure), where 7.0 allows none.

## _STAT {#_stat}
Under `FAM`: `MARRIED` (married without a marriage event in the file) or
`NOT MARRIED` (partners who never married); absent when the events say it.

## _TYPE {#_type}
Under `SOUR`: what kind of source it is: `church_record`, `civil_record`,
`census`, `military_record`, `letter`, `interview`, `photo`, `newspaper`,
`book`, `website`.

## _URL {#_url}
Under `SOUR`: the source's web address.

## _VALUE {#_value}
Under an individual or family event: the text an imported 5.5.1 file had as
the event's value (7.0 allows only `Y` there).
