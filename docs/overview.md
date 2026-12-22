# Overview

Familyinator 3000 is a self-hosted family history app. You use it to record
the people in a family and how they are related, together with events,
places, sources and photos. It runs in the browser on a computer or a phone.

<ExampleSwitch />

<Shot name="desktop-dashboard" alt="The Dashboard" />

## What you can record

| | |
| --- | --- |
| **People** | Any number of names per person, in any script: birth, married, religious, also known as. Patronymics, a "Goes by" name, nicknames. Whether a person is living or deceased is worked out from their dates. |
| **Families** | Up to two partners, married or not, and their children. Each child is a birth, adopted or foster child of each partner. |
| **Events** | Births, baptisms, marriages, deaths, burials, moves, occupations, census entries and custom event types, with the people involved and their roles. |
| **Dates** | Exact, approximate, before, after, between and from–to dates, in the Gregorian or Julian calendar, as in GEDCOM. |
| **Places** | Every name a place has had and every region it has belonged to, with dates. Coordinates for the map. |
| **Sources** | Records, books, letters and websites, with repositories and numbered citations. |
| **Photos** | Photos, document scans and text files, linked to people, events, sources and families. |

## Main features

- **The tree** is laid out automatically around the focus person and shows
  how each person is related to them. → [The tree](./guides/tree)
- **A person's page** shows their names, family, events (including
  conflicting claims), photos and sources on one page. → [People and names](./guides/people-and-names)
- **The timeline** shows lifespans by generation alongside the family's
  events, and lists upcoming birthdays and anniversaries. → [Timeline](./guides/timeline)
- **Research suggestions** list missing information: parents, dates,
  sources, a photo, possible duplicates. → [Research suggestions](./guides/research)
- **Close family** is your own list of people whose birthdays and
  anniversaries you want to be notified about, in the app, by Web Push or by
  ntfy. → [Close family](./guides/close-family)
- **GEDCOM** import and export lets you move an archive from or to another
  program. → [Import](./guides/import-gedcom), [Export](./guides/export)

## Terms

| Term | Meaning |
| --- | --- |
| **Archive** | One family history, with its own people, places, sources and members. It is called a workspace in the app's settings. An account can belong to several archives. |
| **Home person** | The person the archive is viewed from by default, usually yourself. Set it with "This is me" or "Set as home person". |
| **Focus** | The person in the centre of the tree. Relationships on the tree are calculated from this person. |
| **Member** | An account with access to an archive, as its owner, an editor or a viewer. |

## What it is not

- **Not a public website.** Every page requires an account; there is no
  public family page to share.
- **Not a backup.** Back up its database, photo directory, `data-secrets`
  volume and `.env` along with the rest of your server. → [Backup and restore](./install/backup-and-restore)
- **Not a records search.** It stores what you have found; it does not
  search external archives or match records for you.

## Architecture

A FastAPI backend and a Vue web app run in one container, with your own
PostgreSQL 16 or newer database. Photos are stored as plain files in a
directory next to the Compose file. The source code is on
[GitHub](https://github.com/inator3000/familyinator3000) under the AGPL-3.0.
