# Places and the map

Place names and borders change over time. In Familyinator, a place stores
every name it has had and every region it has belonged to, with dates, so
each record can show the place as it was at the time.

<Shot name="desktop-place" alt="Zviahel: names over time" only="kosach" note="Shown from the Kosach family whichever example family is chosen: Zviahel has had three names." />

## Place fields

| Field | Example |
| --- | --- |
| **Type** | Settlement, District, Region, Country, Parish, Building, Cemetery, Other |
| **Names over time** | Звягель until 1795 · Новоград-Волинський 1795–2022 · Звягель since 2022 |
| **Lay in** | The district, region or parish the place belonged to over time: Myrhorod uyezd until 1923, then Myrhorod raion |
| **Coordinates** | Latitude and longitude for the map; enter both or neither |
| **Note** | Information about the place, such as where its records are kept |

Each name has a language and a **When** period: from, until, both or neither
(meaning always). You can enter a year or a full date. If two names are
valid on the same day, the first one is used.

## Historical and current names

Events, sources, and a person's birth and death details show their place
**as of their own date** and **as it is today**:

> Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia · now: … Myrhorod raion, Poltava oblast

The event also keeps the wording from the record ("place as written").

Where there is room for only one place name, such as in the tree panel, on
the People page or on the Dashboard, the app shows the settlement the place
belonged to at the time; for a church, this is its village. If another
settlement has the same name, the next higher place is added:
"Олександрівка, Кіровоградська обл.".

## Add and find places

- Select or create a place in the place field of an event or a source.
- The **Places** page lists all places, with filters by type and by
  **Coordinates** (with or without).
- Search finds a place by any of its names, from any period, in any script.

<ExampleSwitch />

<Shot name="desktop-places" alt="Places" />

A place's page shows its names and jurisdictions over time, the places
within it, its note, sources created there, its photos, and **Events here**
as a single list, sorted **By date** or **By person**.

## Merge places

To combine two records of the same place, select **⋯ → Merge into another
place** on a place's page and pick the place to keep. The dialog lists what the
merge does before anything changes:

| Of the merged place | After the merge |
| --- | --- |
| Names, jurisdictions, places within it | Moved; one that both places have for the same time is kept once |
| Events, sources, photos | Moved |
| Note | Added after the note of the place you keep |
| Coordinates | Used if the place you keep has none; otherwise dropped, and the dialog shows both |
| Type | Dropped; the place you keep has its own |
| Links to its page | Open the place you keep |

A merge cannot be undone. A merge that would put a place inside itself is not
allowed.

## The map

The **Map** page shows every place that has coordinates.

<Shot name="desktop-map" alt="The map" />

| On the map | Description |
| --- | --- |
| A pin | A place, with the number of people who had an event there or at a place within it |
| "N places" | A cluster; zoom in to show the individual places |
| A place without coordinates | Shown at the location of the place it belongs to, if that place has coordinates |
| **Fit** | Zooms to show all places, and all photos when photos are shown |
| "N places have no coordinates" | Opens the Places page filtered to these places |

Select a pin to see the place's location in the hierarchy, its first events,
people and photos, and an **Open place** link.

**Photos** (off by default) also shows photos on the map, either at their
own GPS position (a green dot) or at their place. The setting is saved on
the device.

::: info Coordinates are entered manually
There is no geocoding, and you cannot set a location by clicking the map.
Coordinates are entered in Edit place or imported from a GEDCOM file that
includes them.
:::

The map uses OpenStreetMap tiles unless the server is configured otherwise
([Configuration](../reference/configuration#the-map)). If the tiles do not
load, the map shows a message, and places can still be used.
