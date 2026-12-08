# What it is

Familyinator 3000 is a family history app you run yourself. It keeps the
people in a family, how they are related, and the events, places, sources
and photos that tell their story. You and your family use it in the browser,
on a computer or a phone.

![The Dashboard](/screenshots/desktop-dashboard.webp){.shot}

## What it keeps

| | |
| --- | --- |
| **People** | Any number of names each, in any script: birth, married, religious, also known as. Patronymics, "Goes by", nicknames. Living or deceased, worked out from the dates. |
| **Families** | Up to two partners, married or not, with their children. Each child is a birth, adopted or foster child of each partner. |
| **Events** | Births, baptisms, marriages, deaths, burials, moves, occupations, census entries and your own kinds, with who took part and in what role. |
| **Dates** | Exact, about, before, after, between and from–to, Gregorian or Julian, as GEDCOM writes them. |
| **Places** | Every name a place had, and every region it lay in, with dates. Coordinates for the map. |
| **Sources** | Records, books, letters, websites, with repositories and numbered citations. |
| **Photos** | Photos, document scans and text files, linked to people, events, sources and families. |

## What it does with them

- **The tree** draws itself around whoever is in the centre, and names how
  everyone is related to them. → [The tree](./guides/tree)
- **A person's page** shows their names, family, events with competing
  claims, photos and sources in one place. → [People and names](./guides/people-and-names)
- **The timeline** draws lifespans by generation over the family's events,
  and lists birthdays and anniversaries ahead. → [Timeline](./guides/timeline)
- **Research suggestions** point at what is missing: parents, dates,
  sources, a photo, possible duplicates. → [Research suggestions](./guides/research)
- **Close family** is your own list of people whose dates you want to be
  told about, in the app, by Web Push or by ntfy. → [Close family](./guides/close-family)
- **GEDCOM** brings an archive in from another program and takes it out
  again. → [Import](./guides/import-gedcom), [Export](./guides/export)

## The words it uses

| Word | Meaning |
| --- | --- |
| **Archive** | One family history, with its own people, places, sources and members. The app calls it a workspace in its settings. An account can be in several. |
| **Home person** | The person an archive is told from, usually yourself. "This is me" or "Set as home person" sets it. |
| **Focus** | The person in the centre of the tree. Relations on the tree are counted from them. |
| **Member** | An account in an archive, as its owner, an editor or a viewer. |

## What it is not

- **Not a public website.** Every page needs an account; there is no
  public family page to share.
- **Not a backup.** You back up its database and photo directory with the
  rest of your server. → [Backup and restore](./install/backup-and-restore)
- **Not a records search.** It holds what you found; it does not search
  archives or match records for you.

## How it is built

A FastAPI backend and a Vue web app in one container, next to your own
PostgreSQL 16 or newer. Photos are plain files in a directory beside the
Compose file. The source is on
[GitHub](https://github.com/inator3000/familyinator3000) under the AGPL-3.0.
