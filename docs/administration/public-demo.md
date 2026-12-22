# Running a public demo

`FAMILY_DEMO=1` turns an instance into a public demo: a single shared
account that anyone can sign in with, and data that is reset on a schedule.
[demo.family.inator3000.app](https://demo.family.inator3000.app) runs in this
mode. On all other instances, leave it unset (or `0`); any other value
prevents the app from starting.

## Changes in demo mode

**Sign-in.** The sign-in form is prefilled with the shared account
(`demo` / `familyinator3000`, which is intentionally public), and there is
no option to register.

**While you are signed in**, a line above the account menu shows "Demo ·
resets hourly · next at 15:00", together with the attribution for the demo
data.

**Disabled features.** The server rejects these with 403 `demo.disabled`,
and `params.feature` identifies the feature. The app's controls show that a
feature is disabled before you try to use it.

| Feature | `params.feature` |
| --- | --- |
| Uploads: photos and scans, files for missing media, a GEDCOM import, account and workspace pictures | `uploads` |
| Changes to the shared account: password, email, sign-in settings, the sessions list | `account` |
| Invites and members | `sharing` |
| API tokens | `tokens` |
| Deleting a workspace | `workspace_delete` |
| Adding and renaming workspaces | `workspaces` |
| Settings → Instance | `admin` |
| Web Push and ntfy, and therefore also the daily digest, which is sent as a push notification | `outgoing` |

Everything else works: people, families, events, places, sources, the tree,
the map and the GEDCOM export. Close family dates still appear under the
bell.

## Set up a demo

1. Start with an empty database, and set the following in `.env`:

   ```dotenv
   FAMILY_DEMO=1
   FAMILY_DEMO_RESET_MINUTES=60
   FAMILY_DEMO_PHOTOS_DIR=/app/demo-photos
   BOOTSTRAP_CODE=…   # openssl rand -hex 16; only needed while the database has no accounts
   ```

2. For portraits, mount a persistent directory owned by `10001:10001` in
   `docker-compose.override.yml`. With the bundled PostgreSQL, also add
   `:docker-compose.override.yml` to `COMPOSE_FILE` in `.env`, because Compose
   reads only the files listed there:

   ```yaml
   services:
     app:
       volumes:
         - ./demo-photos:/app/demo-photos
   ```

3. Start the app, download the portraits once, then load the data:

   ```bash
   docker compose up -d
   docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_photos
   docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_reset
   ```

4. Schedule the reset at the times the app displays: every
   `FAMILY_DEMO_RESET_MINUTES` starting from midnight UTC. For an hourly
   reset with cron:

   ```cron
   0 * * * * cd /srv/family-demo && docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_reset
   ```

`FAMILY_DEMO_RESET_MINUTES` must divide evenly into a day (30, 60, 120, …).
The app only displays the time; your scheduler runs the reset.

## The reset

`scripts.demo_reset` only runs when `FAMILY_DEMO=1` is set and the database
has no accounts other than `demo`, so it never erases a real archive (it
exits with code 2 otherwise). It:

1. deletes everything;
2. creates the `demo` account (not an instance admin) with a random
   password;
3. loads the seed through the app's own API and adds the cached portraits;
4. only then sets the public password.

While the reset runs (about half a minute), sign-in is not possible, and
visitors see "The demo is being reset; try again in a minute."

## The data

Two archives of historical people, taken from Wikidata (CC0). Each fact
cites the person's Wikidata item:

| Archive | Home person | Names |
| --- | --- | --- |
| Roosevelt family | Eleanor Roosevelt | English, patronymics off |
| Косачі й Драгоманови | Lesia Ukrainka | Ukrainian, patronymics on |

The first archive in the seed becomes the demo account's own archive, so a
visitor lands in the Roosevelt family after signing in. Each archive's tree
names relations in its own language.

The seed is `backend/scripts/demo/seed.json`. `python -m
scripts.demo.build_seed` rebuilds it byte for byte from the pinned Wikidata
revisions (`--refresh` uses the latest revisions instead);
`backend/scripts/demo/NOTICE` lists every item and revision.

## Portraits

`scripts.demo_photos` downloads each person's portrait once: the image given
in their Wikidata item, or an image selected manually in the seed's
`portrait_overrides`, which takes precedence (the selections and their
licences are listed in `backend/scripts/demo/NOTICE`). It downloads the
800-pixel version from Wikimedia Commons, **public domain and CC0 files
only**; the licence check is the same for both kinds of portrait.

| | |
| --- | --- |
| Rate | One request per second, with a User-Agent that identifies this project |
| Other licences | Skipped, with the reason recorded (`<key>.refused`) |
| A file that is no longer on Commons | Recorded (`<key>.missing`) and never requested again |
| An unexpected response | Stops the run (exit 1) and keeps the files already downloaded. Run it again to resume |

Each reset then adds the cached portraits to their people, with the author,
licence and source page in the photo's description; the reset itself never
downloads anything. Without the directory, the demo has no portraits. The
images are never committed to the repository. Back up the directory, because
refilling it means downloading everything from Commons again.

## `GET /api/demo`

Public. Returns `enabled` and, on a demo instance, `reset_minutes`,
`next_reset_at`, the shared account and the `credits` for the demo data
(Wikidata, plus Wikimedia Commons if the last reset added portraits).
