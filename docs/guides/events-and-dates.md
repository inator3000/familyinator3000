# Events and dates

An event records something that happened to one or more people, with a date
and a place: a birth, a marriage, a move. Dates are entered as they appear
in the records, including uncertain dates.

<ExampleSwitch />

<Shot name="desktop-event" roosevelt="Eleanor Roosevelt's birth" kosach="Lesia Ukrainka's birth" />

## Event types

| Applies to | Types |
| --- | --- |
| **A person** | Birth, Baptism, Death, Burial, Cremation, Residence, Move, Occupation, Education, Military service, Emigration, Immigration, Census, or a **Custom event** with a name you choose ("Name day") |
| **A family** | Marriage, Divorce, Engagement, Annulment, Separation, or a **Custom family event** |

Add an event from the Events card on a person's page, or from Edit family.

## Event fields

| Field | Notes |
| --- | --- |
| Date | Any [genealogical date](#dates) (see below) |
| Place | Chosen from the archive's places, or created while you edit the event ([Places](./places)) |
| Place as written | The place name exactly as written in the record, such as "s. Sorochintsy, Myrgorod uyezd", stored alongside the place |
| People | The people the event is about, and other participants with their role: witness, godparent, officiant, informant, other |
| Description, note | Information from the record or from the family |
| Sources | Citations with page, quality and text ([Sources](./sources)) |
| Photos & scans | Certificates, photos taken at the event |

Each event has its own page, `/events/<id>`, which shows all of these
fields, the place name at the time of the event and today, and the event's
photos as a gallery. Event titles on a person's page, the Timeline, a place
and a source link to this page.

## Conflicting records

Records sometimes disagree, for example one gives a birth year of 1871 and
another 1872. You can keep both. The Events card shows conflicting claims
side by side; **Make preferred** selects the one shown everywhere else. Two
births whose dates cannot both be correct are marked as a
[conflict](./sources#proof-marks).

## Dates

A date field accepts dates in the forms used in records and shows how the
date will be interpreted as you type.

| Kind | Enter | Displayed as |
| --- | --- | --- |
| Exact | `14.05.1921`, `1921-05-14`, `14 May 1921`, `May 14, 1921` | 14 May 1921 |
| Month or year | `05.1921`, `May 1921`, `1921` | May 1921 |
| About | qualifier **About**, or `c. 1890`, `circa 1890`, `бл. 1890`, `близько 1890` | abt. 1890 |
| Before, After | qualifier **Before** / **After**, or `before 1890`, `до 1890`, `after 1890`, `після 1890` | bef. 1890, aft. 1890 |
| Between | qualifier **Between**, two dates, or `між 1880 і 1885` | bet. 1880 and 1885 |
| From–to | qualifier **From–to**, two dates | 1914–1918 |

It also accepts Ukrainian and Russian month names followed by the word for
"year", as written in metric books: `7 липня 2012 р.`, `9 мая 1945 г.`.

A date that can mean two different days is not guessed. `03/04/1960` is 3 April
in some countries and 4 March in others, so the field asks you to write the
month as a word: `3 Apr 1960`.

::: tip Julian dates
Tick **Julian calendar (O.S.)** for dates from metric books before 1918.
The date is shown as written, "21 Feb 1894 O.S.", and converted to the
Gregorian calendar for calculating ages and sorting.
:::

### Unsupported formats

- Dates with slashes (`12/05/1921`) and two-digit years are not accepted;
  the field shows how to enter them instead.
- A dual year such as `1799/00` is stored as text.

### Dates from other programs

GEDCOM files can contain **Calculated**, **Estimated**, **From** or **To**
dates, or a date phrase. These are kept and displayed ("calc.", "est."). The
date picker shows such a qualifier as long as the date still has it, and
keeps the phrase.

## Approximate dates

"About 1890" is treated as a range of five years on either side: ages, the
living or deceased rule and sorting use 1885–1895.

| Where | How approximate dates are shown |
| --- | --- |
| Tree cards | Lifespans are shown as "c. 1890", "<1890", ">1890", "1886/88" |
| Timeline | The end of the lifespan bar fades out |
| Upcoming | Included only when **Approximate and month-only dates** is enabled, and then shown as "turns abt. 39" ([Timeline](./timeline#upcoming-settings)) |

## Time zone

Everything calculated relative to today (birthdays, ages, the living or
deceased rule and current place names) uses your local date: the time zone
set in **Settings → Preferences**, or your browser's time zone if none is
set. For example, at 00:30 on 21 October in Kyiv, a person born on
21 October is already shown as a year older under Today.
