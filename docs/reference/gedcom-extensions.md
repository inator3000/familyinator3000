# GEDCOM extensions

GEDCOM has no standard tags for some of the data Familyinator stores, such
as a patronymic or a "Goes by" name. The export writes this data with the
extension tags listed on this page, and the import reads them back.

| | |
| --- | --- |
| **GEDCOM 7.0** | `HEAD.SCHMA` declares every extension tag defined by Familyinator that the export writes, each with the URL of its section below, such as `…/reference/gedcom-extensions#_stat` |
| **GEDCOM 5.5.1** | The same tags, without a schema |
| **Files exported by earlier versions** | Refer to the same sections at the project's previous address. Familyinator imports them in the same way |
| **Lines kept from an import** | A line written by another program that Familyinator has no field for is exported again with its original tag in its original position, and is not declared here |

See [Export](../guides/export) and [Import a GEDCOM file](../guides/import-gedcom).

## Tags

| Tag | Context | Meaning |
| --- | --- | --- |
| [`_ABBR`](#_abbr) | `REPO` | A repository's short name |
| [`_DATE`](#_date) | media `OBJE` | When the photo or document was created |
| [`_FREL`](#_frel) | `INDI.FAMC` | The child's relationship to the first partner |
| [`_KIND`](#_kind) | media `OBJE` | Photo, scan or document |
| [`_LIVING`](#_living) | `INDI` | A manual setting for whether the person is living |
| [`_MILT`](#_milt) | `INDI` | Military service |
| [`_MREL`](#_mrel) | `INDI.FAMC` | The child's relationship to the second partner |
| [`_PATR`](#_patr) | `NAME`, `NAME.TRAN` | The patronymic |
| [`_PLAC`](#_plac) | media `OBJE` | Where the photo or document was created |
| [`_FAM_CROP`](#_fam_crop) | a person’s `OBJE` link | The portrait square |
| [`_PRIM`](#_prim) | a person's `OBJE` link | The portrait |
| [`_RUFNAME`](#_rufname) | `NAME`, `NAME.TRAN` | The name the person goes by |
| [`_SEPR`](#_sepr) | `FAM` | Separation of the partners |
| [`_SOUR`](#_sour) | `INDI.FAMC` | A citation for the child's link to the family |
| [`_STAT`](#_stat) | `FAM` | Married, or never married |
| [`_TYPE`](#_type) | `SOUR` | The source type |
| [`_URL`](#_url) | `SOUR` | The source's web address |
| [`_VALUE`](#_value) | an event | The value text of a 5.5.1 event |

## _ABBR {#_abbr}
Under `REPO`: the repository's short name.

## _DATE {#_date}
Under a media `OBJE` record: when the photo or document was created, as a
GEDCOM date (`PHRASE` allowed).

## _FREL {#_frel}
Under `INDI.FAMC`: the child's relationship to the family's first partner
(`Birth`, `Adopted`, `Foster` or `Unknown`). Written together with `_MREL`
when the child's relationships to the two partners differ, which `PEDI`
cannot express.

## _KIND {#_kind}
Under a media `OBJE` record: `photo`, `scan` or `document`.

## _LIVING {#_living}
Under `INDI`: `Y` or `N`, set manually by the user to indicate whether the
person is living. It overrides the rule that determines this from dates.

## _MILT {#_milt}
An individual event: military service (with date, place and `TYPE`, like
any other event).

## _MREL {#_mrel}
Under `INDI.FAMC`: the child's relationship to the family's second partner;
see `_FREL`.

## _PATR {#_patr}
Under `NAME` and `NAME.TRAN`: the patronymic ("Петрович"), a name part that
has no standard GEDCOM tag.

## _PLAC {#_plac}
Under a media `OBJE` record: where the photo or document was created, as a
`PLAC` structure.

## _FAM_CROP {#_fam_crop}
On the primary photo link in either GEDCOM version: four space-separated numbers
(left, top, width, height), as fractions of the upright photo. This square is
independent of the marked area (`CROP` or `_CROP`). Without a usable square,
Familyinator cuts a portrait around the marked area or uses its default framing.

## _PRIM {#_prim}
Under a person's `OBJE` link: `Y` marks the photo used as the person's
portrait.

## _RUFNAME {#_rufname}
Under `NAME` and `NAME.TRAN`: the name the person goes by ("Woodrow" in
`GIVN Thomas Woodrow`), one or more consecutive words of the given names.
Gramps and German programs (Rufname) use the same tag.

## _SEPR {#_sepr}
A family event: separation of the partners (with date and place, like any
other event).

## _SOUR {#_sour}
Under `INDI.FAMC`: a citation for the child's link to the family (the
`SOURCE_CITATION` structure), which GEDCOM 7.0 does not allow there.

## _STAT {#_stat}
Under `FAM`: `MARRIED` (married, but without a marriage event in the file)
or `NOT MARRIED` (partners who never married). Omitted when the events
already make this clear.

## _TYPE {#_type}
Under `SOUR`: the source type: `church_record`, `civil_record`,
`census`, `military_record`, `letter`, `interview`, `photo`, `newspaper`,
`book`, `website`.

## _URL {#_url}
Under `SOUR`: the source's web address.

## _VALUE {#_value}
Under an individual or family event: the event's value text from an imported
5.5.1 file (GEDCOM 7.0 only allows `Y` there).
