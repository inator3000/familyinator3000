# Third-party notices

Familyinator3000 is licensed under the GNU Affero General Public License v3.0
(see [LICENSE](LICENSE)). This file lists material in this repository, or shipped
in its container image, that comes from elsewhere and keeps its own license.

## Data in this repository

### The Shevchenko GEDCOM fixture

- File: `backend/tests/fixtures/gedcom/seven.ged` (a test fixture; not in the
  container image).
- Content: Taras Shevchenko (1814–1861) and his parents, with names, dates
  and places as published in his biographies, the archive that keeps such
  records (Central State Historical Archive of Ukraine, Kyiv), and made-up
  records the import tests need. The historical facts are in the public
  domain; the file itself was written for this project and is under its
  license.

## The demo's data

### The demo seed (Wikidata)

- Files: `backend/scripts/demo/seed.json`, built by
  `backend/scripts/demo/build_seed.py`; `backend/scripts/demo/NOTICE` lists
  every Wikidata item read with the revision it was read at.
- Content: two families of people who died long ago (none born after 1920):
  Lesia Ukrainka's (the Kosaches and the Drahomanovs) and the Roosevelts.
  Names, dates and places of birth, death and burial, parents, spouses,
  short descriptions, and the places' names and jurisdictions over time and
  coordinates, all from Wikidata.
- License: Wikidata's structured data is under CC0 1.0 Universal
  (<https://creativecommons.org/publicdomain/zero/1.0/>). No Wikipedia text is
  used. The demo credits Wikidata on its sign-in page and above the account.

### The demo's portraits (Wikimedia Commons)

- Not in this repository or its image: `scripts.demo_photos` fetches them on
  the demo's host from Wikimedia Commons (<https://commons.wikimedia.org/>),
  each the file the person's Wikidata item names as its image, or for three
  people (Franklin, Eleanor and Sara Delano Roosevelt, whose Wikidata images
  are CC BY 2.0) a public-domain or CC0 file chosen by hand
  (`backend/scripts/demo/NOTICE` lists each with its licence).
- License: only files Commons marks as public domain or CC0 are kept; any
  other licence is skipped. Each kept photo carries its credit (author,
  licence, Commons file page) as its description, and the demo credits
  Wikimedia Commons on its sign-in page and above the account.

## Shipped in the built frontend

The full licence texts of everything below are in `third-party-licenses.md`,
which the frontend build writes next to the app: an instance serves it at
`/third-party-licenses.md`, and the image has it in `/app/static/`.

The frontend bundle includes these direct dependencies, installed from npm at
build time:

| Package | License |
| --- | --- |
| `@inator3000/ui-kit` | MIT |
| `leaflet` (the Map page) | BSD-2-Clause |
| `leaflet.markercluster` | MIT |
| `pinia` | MIT |
| `vue` | MIT |
| `vue-router` | MIT |

Their own runtime dependencies come along, each under its license as recorded
in `frontend/package-lock.json`: the `@vue/*` runtime packages and
`@vue/devtools-api` (MIT).

`@inator3000/ui-kit` ships the **Inter** and **JetBrains Mono** variable fonts,
which their authors publish under the SIL Open Font License 1.1, and icons from
[Lucide](https://lucide.dev) (ISC License); the app uses them for its
interface.

`@inator3000/ui-kit` and `inator-backend-kit` are this project's shared kits.
Both are MIT-licensed; each ships its LICENSE in its package.

## Map tiles

The Map page draws tiles from a tile server it is configured with
(`MAP_TILE_URL`); none are in this repository or its image. The default is the
OpenStreetMap tile server: the map data is © OpenStreetMap contributors,
available under the Open Database License
(<https://www.openstreetmap.org/copyright>), and the page shows the credit set in
`MAP_TILE_ATTRIBUTION` on the map. An instance that uses another server sets
that server's credit there and follows its usage policy.

## Backend dependencies

The backend's Python dependencies (`inator-backend-kit`, see above; FastAPI,
SQLAlchemy, Alembic, asyncpg, Pillow, psycopg2 and the rest of
`backend/uv.lock`) are installed from their package indexes at build time and
keep their own licenses. The container image contains them unmodified; their
license files are in the image's `site-packages`.
