# Places and the map

Places change their names and borders. A place in Familyinator keeps every
name it had and every region it lay in, with dates, so each record names it
as it was then.

![Zviahel: names over time](/screenshots/desktop-place.webp){.shot}

## What a place holds

| Field | Example |
| --- | --- |
| **Type** | Settlement, District, Region, Country, Parish, Building, Cemetery, Other |
| **Names over time** | Звягель until 1795 · Новоград-Волинський 1795–2022 · Звягель since 2022 |
| **Lay in** | Its district, region or parish over time: Myrhorod uyezd until 1923, then Myrhorod raion |
| **Coordinates** | Latitude and longitude, both or neither, for the map |
| **Note** | What is known about the place, where its records are |

Each name has a language and a **When**: from, until, both or neither
(always). A year or a full date works. Of two names in use on one day, the
first wins.

## How records name a place

Every event, source and vital names its place **as of its own date**, and
**as it is today**:

> Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia · now: … Myrhorod raion, Poltava oblast

The event still keeps the record's own wording ("place as written").

Where a line has room for one place only, such as the tree's panel, People
or the Dashboard, it names the settlement the place lay in then: a church
gives its village. When another settlement has the same name, the place
above it is added: "Олександрівка, Кіровоградська обл.".

## Add and find places

- Pick or create a place from the place field of an event or a source.
- **Places** lists every place, with filters by type and by
  **Coordinates** (with or without).
- Search finds a place by any name of any era, in any script.

![Places](/screenshots/desktop-places.webp){.shot}

A place's page shows its names and jurisdictions over time, the places
inside it, its note, the sources made there, its photos, and **Events here**
as one list, **By date** or **By person**.

## Merge places

**⋯ → Merge into another place** on a place's page makes two records of
one place one: their names, jurisdictions, the places
inside them, events and sources move to the one that stays. A merge that
would put a place inside itself is refused.

## The map

**Map** draws every place with coordinates.

![The map](/screenshots/desktop-map.webp){.shot}

| On the map | What it is |
| --- | --- |
| A pin | A place, with the number of people who had an event there or at a place inside it |
| "N places" | A cluster; zoom in to split it |
| A place without coordinates | Drawn at the pinned place it lies in |
| **Fit** | Every place, and every photo while photos show |
| "N places have no coordinates" | Opens Places filtered to them |

A pin opens its place: where it lies, its first events, people and photos,
and **Open place**.

**Photos** (off by default) shows photos too: at their own GPS position (a
green dot), or at their place. The app remembers the switch on the device.

::: info Coordinates come from you
There is no geocoder and no placing by click. Coordinates come from Edit
place, or from a GEDCOM import whose places carry them.
:::

The tiles are OpenStreetMap's unless the server says otherwise
([Configuration](../reference/configuration#the-map)). When they do not load,
the map says so, and places still work.
