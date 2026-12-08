# Events and dates

An event is something that happened, on a date, at a place, to someone:
a birth, a marriage, a move. Dates are written the way records give them,
including the uncertain ones.

![An event's page](/screenshots/desktop-event.webp){.shot}

## Event types

| For | Types |
| --- | --- |
| **A person** | Birth, Baptism, Death, Burial, Cremation, Residence, Move, Occupation, Education, Military service, Emigration, Immigration, Census, or a **Custom event** you name ("Name day") |
| **A family** | Marriage, Divorce, Engagement, Annulment, Separation, or a **Custom family event** |

Add an event from the Events card on a person's page, or from Edit family.

## What an event holds

| Field | Notes |
| --- | --- |
| Date | Any [genealogical date](#dates), below |
| Place | Picked from the archive's places, or made on the spot ([Places](./places)) |
| Place as written | The record's own words, "s. Sorochintsy, Myrgorod uyezd", kept beside the place |
| People | Who the event is about, and others with their role: witness, godparent, officiant, informant, other |
| Description, note | What the record or the family says |
| Sources | Each citation with page, quality and text ([Sources](./sources)) |
| Photos & scans | Certificates, photos of the day |

Every event has its own page, `/events/<id>`, with all of that, its place as
named then and today, and its photos as a gallery. Event titles link to it
from the person, the Timeline, a place and a source.

## Competing records

Two records may disagree: a birth in 1871 in one, 1872 in another. Keep both.
The Events card shows competing claims side by side; **Make preferred**
chooses the one shown everywhere. Two births whose dates cannot both be true
are marked as a [conflict](./sources#proof-marks).

## Dates

A date field takes what records say, and shows how it reads as you type.

| Kind | Type it as | Reads as |
| --- | --- | --- |
| Exact | `14.05.1921`, `1921-05-14`, `14 May 1921` | 14 May 1921 |
| Month or year | `05.1921`, `May 1921`, `1921` | May 1921 |
| About | qualifier **About** | abt. 1890 |
| Before, After | qualifier **Before** / **After** | bef. 1890, aft. 1890 |
| Between | qualifier **Between**, two dates | bet. 1880 and 1885 |
| From–to | qualifier **From–to**, two dates | 1914–1918 |

It also reads Ukrainian and Russian month names with the year word, as
metric books write them: `7 липня 2012 р.`, `9 мая 1945 г.`.

::: tip Julian dates
Tick **Julian calendar (O.S.)** for dates from metric books before 1918.
The date is shown as written, "21 Feb 1894 O.S.", and counted in the
Gregorian calendar for ages and order.
:::

### What is refused

- Slashed dates (`12/05/1921`) and two-digit years: the field says how to
  write them instead.
- A dual year such as `1799/00` is kept as text.

### Dates from other programs

GEDCOM files may bring **Calculated**, **Estimated**, **From** or **To**
dates, or a date phrase. They are kept and shown ("calc.", "est."); the
picker shows such a qualifier while it is the date's own, and keeps the
phrase.

## Approximate dates

"About 1890" reaches five years either way: ages, the living rule and order
treat it as 1885–1895.

| Where | An approximate date |
| --- | --- |
| Tree cards | Lifespans read "c. 1890", "<1890", ">1890", "1886/88" |
| Timeline | The lifespan's end fades |
| Upcoming | Counted only when **Approximate and month-only dates** is on, and then read "turns abt. 39" ([Timeline](./timeline#upcoming-settings)) |

## Today is your date

Everything counted to today, birthdays, ages, the living rule and places
named as of today, follows your own calendar date: the time zone in
**Settings → Preferences**, else your browser's. At 00:30 on 21 October in
Kyiv, someone born that day turns a year older, Today.
