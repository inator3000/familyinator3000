# Running a public demo

`FAMILY_DEMO=1` makes an instance a public demo: one shared account anyone
may sign in with, its data reset on a schedule. It is how
[demo.family.inator3000.app](https://demo.family.inator3000.app) runs. Leave
it unset (or `0`) everywhere else; any other value stops the app at start.

## What demo mode changes

**Signing in.** The sign-in page comes filled in with the shared account
(`demo` / `familyinator3000`, public on purpose) and offers no sign-up.

**While signed in**, a line above the account says "Demo · resets hourly ·
next at 15:00", with the credits of the demo's data.

**Turned off**, each refused by the server with 403 `demo.disabled`, its
`params.feature` naming what is off. The app's controls say so before anyone
tries.

| Feature | `params.feature` |
| --- | --- |
| Uploads: photos and scans, files for missing media, a GEDCOM import, account and workspace pictures | `uploads` |
| Changes to the shared account: password, e-mail, sign-in settings, the sessions list | `account` |
| Invites and members | `sharing` |
| API tokens | `tokens` |
| Deleting a workspace | `workspace_delete` |
| Settings → Instance | `admin` |
| Web Push and ntfy, so also the daily digest, which is pushed | `outgoing` |

Everything else works: people, families, events, places, sources, the tree,
the map and the GEDCOM export. Close family dates still reach the bell.

## Set up a demo

1. Start with an empty database, and set in `.env`:

   ```dotenv
   FAMILY_DEMO=1
   FAMILY_DEMO_RESET_MINUTES=60
   FAMILY_DEMO_PHOTOS_DIR=/app/demo-photos
   BOOTSTRAP_CODE=…   # anything; needed only while the database has no account
   ```

2. For portraits, mount a persistent directory owned by `10001:10001` in
   `docker-compose.override.yml`:

   ```yaml
   services:
     app:
       volumes:
         - ./demo-photos:/app/demo-photos
   ```

3. Start the app, fetch the portraits once, then load the data:

   ```bash
   docker compose up -d
   docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_photos
   docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_reset
   ```

4. Schedule the reset at the times the app announces: every
   `FAMILY_DEMO_RESET_MINUTES` from midnight UTC. Hourly with cron:

   ```cron
   0 * * * * cd /srv/family-demo && docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_reset
   ```

`FAMILY_DEMO_RESET_MINUTES` must divide a day (30, 60, 120, …). The app only
shows the time; your scheduler runs the reset.

## The reset

`scripts.demo_reset` refuses unless `FAMILY_DEMO=1`, and refuses a database
with any account but `demo`, so it never wipes a real archive (exit code 2).
It:

1. deletes everything;
2. makes the `demo` account (not an instance admin) with a password nobody
   knows;
3. loads the seed through the app's own API and adds the cached portraits;
4. only then sets the public password.

While it runs, about half a minute, the demo takes no sign-in, and a visitor
is told "The demo is being reset; try again in a minute."

## The data

Two archives of people who died long ago, from Wikidata (CC0), each fact
citing the person's Wikidata item:

| Archive | Home person | Names |
| --- | --- | --- |
| Косачі й Драгоманови | Lesia Ukrainka | Ukrainian, patronymics on |
| Roosevelt family | Eleanor Roosevelt | English, patronymics off |

The seed is `backend/scripts/demo/seed.json`. `python -m
scripts.demo.build_seed` rebuilds it byte for byte from the Wikidata
revisions it pins (`--refresh` reads the latest ones);
`backend/scripts/demo/NOTICE` lists every item and revision.

## Portraits

`scripts.demo_photos` fetches, once, each person's portrait named by their
Wikidata item, or chosen by hand in the seed's `portrait_overrides` (which
wins over the item's; the choices and their licences are in
`backend/scripts/demo/NOTICE`): Wikimedia Commons' 800-pixel rendering,
**public-domain and CC0 files only**, checked the same way either way.

| | |
| --- | --- |
| Pace | One request a second, under a User-Agent naming this project |
| Another licence | Skipped with the reason (`<key>.refused`) |
| A file Commons no longer has | Remembered (`<key>.missing`), never asked again |
| An unexpected answer | Stops the run (exit 1), keeping what it has. Run it again to resume |

Every reset then adds each cached portrait to its person, with its author,
licence and source page as the photo's description; the reset never
fetches. Without the directory the demo has no portraits. The pictures are
never committed. Back the directory up: refilling it asks Commons again.

## `GET /api/demo`

Public. Answers `enabled`, and on a demo `reset_minutes`, `next_reset_at`,
the shared account and the `credits` for the demo's data (Wikidata, plus
Wikimedia Commons while the last reset added portraits).
