# Familyinator3000

A self-hosted family history app: the people in a family, how they are
related, and the events, places, sources and photos that tell their story. The
application is a FastAPI backend with a Vue 3 SPA.

What works today: people with their names in any script, families, events
with genealogical dates, and the screens around them — Home (the home person,
totals, upcoming dates, research to-do), the Tree (a pan / zoom canvas laid out
automatically around a focus person, with a panel to add relatives in place),
People (search across scripts, filters) and each person's page (family
diagram, relatives, events with competing claims). Editing people and events,
places and sources, photos and GEDCOM import / export.

## Self-hosted

Changes that matter to people who run their own Familyinator3000 are in
[`CHANGELOG.md`](CHANGELOG.md); read the new version's section before any
upgrade, and back up the database.

### Requirements

- **PostgreSQL is yours.** No Compose file here runs a database: create an
  empty database owned by its own role on PostgreSQL 16 or newer, and point
  `DATABASE_URL` at it. Releases are tested against PostgreSQL 18, the version
  production runs.
- Docker with Compose v2, and a reverse proxy in front of the app for HTTPS
  (see "Self-hosted network boundary").

### Setup

Copy `.env.example` to `.env`, replace every placeholder (`JWT_SECRET` needs at
least 32 bytes, or the app refuses to start), set `BOOTSTRAP_CODE`
(`openssl rand -hex 16`; against an empty database the app refuses to start
without it), and expose read-only package credentials while building:

```bash
export REGISTRY_USER=your-gitea-user
export REGISTRY_PASSWORD=your-package-read-token
docker compose -f docker-compose.yml -f docker-compose.build.yml build
docker compose up -d
```

Open the Register page and create the first account with the `BOOTSTRAP_CODE`
from `.env` as its invite code; that account is the instance admin. Then remove
the variable from `.env` (with accounts it is ignored, one warning) and invite
everyone else from Settings → Invites. See "First account, admin and single sign-on".

An invite made in Settings stays redeemable for `INVITE_TTL_DAYS` days (7 when
unset); the Generate invite dialog does not ask.

The default `docker-compose.yml` is runtime-only; source builds explicitly add
`docker-compose.build.yml`. For a combined build and startup, use:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

Ordinary `docker compose logs` and `ps` need only the runtime configuration, not
package-registry credentials or build metadata. A source build updates by
rebuilding the new source with the same two commands; a published release by
one command sequence:

```bash
# Set APP_IMAGE in .env to the published image you chose first
# (see "Choosing an image"); a source build leaves it unset.
docker compose pull
docker compose up -d
```

With `AUTO_MIGRATE` unset, the app waits for PostgreSQL, acquires a stable
database-scoped advisory lock, applies `alembic upgrade head`, validates the
head schema, and then starts the API. Concurrent app starts cannot migrate in
parallel, and a failed migration prevents the new API from starting.

Browser sign-in keeps access tokens in memory and refresh sessions in
host-only HttpOnly cookies. `BROWSER_SESSION_PUBLIC_ORIGIN` is required: set it
to the exact origin browsers use (for example `https://family.example.com`); the
app refuses to start without it. HTTPS and `Secure` cookies are the default. A
plain-HTTP local/LAN install must set both the exact public origin and the
explicit acknowledgement:

```dotenv
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.1.20:8000
BROWSER_SESSION_ALLOW_INSECURE=1
```

Public HTTP origins are rejected at startup; only local/LAN hosts are accepted
in this mode. `HttpOnly`, `SameSite=Strict`, rotation, replay detection, and
server-side revocation stay enabled.

Creating an API token (`POST /api/tokens`) takes `name` and `expiresIn` from a
signed-in session; it does not ask for the account's password (an account that
signs in through single sign-on has none). A `currentPassword` sent by an older
script is ignored. `GET /api/tokens/whoami` with `X-API-Token` says which
account and workspace a token acts for.

Optional settings, listed with their defaults at the end of `.env.example`:
Swagger UI at `/docs` and ReDoc at `/redoc` are on; `ENABLE_API_DOCS=0`
turns them off (`/openapi.json` is always served). `DB_POOL_SIZE` (5) and
`DB_MAX_OVERFLOW` (5) size the app's database pool;
`DB_STATEMENT_TIMEOUT_SECONDS` (30) and
`DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS` (60) let PostgreSQL cancel a longer
statement and end a session left idle inside a transaction; `0` leaves
PostgreSQL's own setting (no limit by default).

## First account, admin and single sign-on

The first account registers with `BOOTSTRAP_CODE` and is the instance admin.
An install upgraded from an earlier release (migration `0026_instance_admin`)
makes its oldest account the admin when it has none; an install that already
has an admin keeps its roles.

The admin has Settings → Instance: **Users** (make or remove admins, disable
and enable accounts, a one-time password-reset link; Familyinator deletes no
accounts, since an archive keeps who wrote what: disable one instead) and
**Registration** (open, invite-only or closed; who may make invites: everyone
on an install that had accounts before the upgrade, as before, the admin only
on a new one). Disabling an account signs it out and revokes its API tokens;
enabling it again lets it sign in, its old tokens stay revoked. Invites are
stored as their SHA-256 and last four characters: the list shows
`FAMILY-••••-••••-XXXX`, and the code itself only once, as it is made. Codes
handed out before the upgrade keep working.

Every account may set a picture (Settings → Account); the server crops and
re-encodes it. A workspace has its own picture (Settings → Workspace → General).

Single sign-on with an OpenID Connect provider (Authentik first) is off until
`OIDC_ISSUER` and `OIDC_CLIENT_ID` are set. The provider's redirect URI is
`<BROWSER_SESSION_PUBLIC_ORIGIN>/api/auth/oidc/sso/callback` (Settings →
Instance → Registration shows it); accounts link it from Settings → Account.
Accounts are matched by the provider's subject only, never by e-mail.

| variable | default | meaning |
|---|---|---|
| `OIDC_ISSUER` | unset | the provider's issuer URL, `https://` only, exactly as its discovery document names it |
| `OIDC_CLIENT_ID` | unset | the client ID at the provider |
| `OIDC_CLIENT_SECRET` | unset | the client secret; unset makes a public client (PKCE only). Never stored or shown |
| `OIDC_BUTTON_LABEL` | `SSO` | the provider's name on the sign-in button: "Sign in with Authentik" |
| `OIDC_ENABLED` | `on` once configured | `off` hides the button and keeps the other values |
| `OIDC_AUTO_REGISTER` | `off` | `on` makes an account on the first sign-in of an identity nobody has linked |
| `PASSWORD_LOGIN` | `on` | `off` turns password sign-in off for everyone, but only once an admin has linked their own account |
| `PASSWORD_LOGIN_BREAK_GLASS` | `off` | emergency only, see below |
| `OIDC_LOGOUT_AT_PROVIDER` | `on` | signing out of a single sign-on session also signs out at the provider (its "You've logged out" page); `off` signs out of Familyinator only |

Signing out at Authentik too (on by default): leave the provider's *Post logout
redirect URIs* **empty** (a registered one makes Authentik demand an ID token
Familyinator does not keep), and set the application's *Launch URL* to
`https://<your origin>/login` (its "Log back into" button).

Optional, so Authentik can end Familyinator sessions (sign-out at Authentik, a
deactivated user): on the provider set *Logout URI*
`https://<your origin>/api/auth/oidc/sso/backchannel-logout` and *Logout Method*
**Back-channel** (Authentik 2025.8 or later). It ends every single sign-on
session of that account in Familyinator.

`PASSWORD_LOGIN_BREAK_GLASS` (`1`, `true`, `yes` or `on` count as on) lets admins
sign in with their password while `PASSWORD_LOGIN=off`, for when the provider is
down: set it, restart, sign in as an admin, then remove it and restart again.

If a value cannot be used, the app does not start, and the log names the
variable.

## Storage

Photos, document scans and portraits are stored under `FAMILY_FILES_DIR`,
`/app/family-files` inside the container. `docker-compose.yml` bind-mounts it
from `FAMILY_FILES_HOST_DIR`, by default `./family-files` next to the compose
file, so the files live in a plain host directory: **back it up together with
the database** (the database holds titles, dates, links and crops; the
directory holds the bytes; see [Backup and restore](#backup-and-restore)). Files are named by generated ids
(`<workspace id>/<media id>.orig`, `.thumb` and `.preview` for an image's
480 px and 1600 px WebP copies, `<portrait id>.portrait` for a person's
256 px square); the uploaded name is kept in the database only.

The API runs as `10001:10001`. Docker creates a missing bind-mount source as
`root:root`, which is what the first start finds, so Compose starts the
image's small launcher as root with only `CHOWN`, `DAC_OVERRIDE`, `SETUID` and
`SETGID`. It hands the directory (and anything a root process left in it) to
`10001:10001` with backend-kit's descriptor-pinned handoff, which refuses
symlinks, nested mounts, hard links and special files, then drops to
`10001:10001` with no capabilities and no-new-privileges before it starts the
API. The migration commands skip the handoff. No `chown` by hand is needed.
Uploads larger than 1 MiB spool to `family-files/.multipart-spool` instead of
the 64 MiB memory-backed `/tmp`.

Photos: JPEG, PNG, WebP or AVIF (HEIC is refused: Pillow has no decoder for
it; phones convert to JPEG when they upload). Scans: those or PDF. Documents:
those, PDF or plain UTF-8 text. Types are judged by the bytes, never by the
name or the client's `Content-Type`. The original is kept as uploaded; the
WebP copies carry no metadata (EXIF orientation applied, GPS dropped). One
image is decoded at a time and only at preview scale where the format allows
it (baseline JPEG); a PNG or progressive JPEG over 40 MP or a WebP/AVIF over
16 MP is refused (422), so one decode stays under ~400 MiB of the
container's 1 GiB; a portrait is rendered from the original the same way.
One file is at most `FAMILY_FILE_MAX_BYTES` (25 MiB; larger answers 413), an
upload carries at most `FAMILY_UPLOAD_FILES_MAX` (10) files within that size,
and an archive holds at most `FAMILY_MEDIA_MAX` (20000) media (409). File
reads need the API's credentials, stay inside the caller's workspace and are
served with `X-Content-Type-Options: nosniff`, a sandboxing CSP and
`Cache-Control: private, no-cache` with an `ETag`: a browser revalidates every
read (304 while it still holds a session and the current copy), so a signed-out
browser cannot show a cached photo.

### GEDCOM import

`/import` takes a GEDCOM file (`.ged`, 5.5.1 or 7.0) or a ZIP holding one with
its media (`.zip`, `.gdz`). The upload waits under `FAMILY_FILES_DIR/.imports`
while it is reviewed and imported, and is removed when the import ends or is
discarded. Its preview reads the whole file (nothing is written); the import
runs in the app's background worker (one per archive at a time, resumable after
a restart, cancel removes what it wrote), and "Undo this import" deletes what
it created. Limits, all overridable: the upload `FAMILY_IMPORT_MAX_BYTES`
(1 GiB; the proxy allows 2000 MB), the GEDCOM text in it
`FAMILY_IMPORT_GEDCOM_MAX_BYTES` (64 MiB), `FAMILY_IMPORT_MAX_ENTRIES` (20 000
ZIP entries), `FAMILY_IMPORT_MAX_LINES` (2 000 000) and
`FAMILY_IMPORT_MAX_RECORDS` (200 000); a level deeper than 32 or a value
longer than 1 MB is refused or cut, each media file keeps the upload limits
above. A 5 000-person file (2.2 MB) imports in about 10 s at 160 MiB, a
20 000-person one in 15 s at 330 MiB.

### GEDCOM export

`GET /api/export/gedcom?version=7.0|5.5.1` (Settings → Archive, or the Import
page) streams the whole archive as one UTF-8 `.ged`; `&with_media=true` makes it
a GEDZIP (`.gdz`, 7.0) or a ZIP with a `media/` folder (5.5.1) holding the
stored files. Pointers stay the same from one export to the next (an imported
record keeps its xref when free), places are written as named on each event's
date, and every line an import kept goes back where it came from. The 7.0 file
keeps the 7.0 structure rules (`app/domain/gedcom/check.py`): a kept tag 7.0
does not allow where it stands is written as an extension tag (`RIN` →
`_RIN`), and `HEAD.SCHMA` documents every extension tag the export writes
itself ([docs/gedcom-extensions.md](docs/gedcom-extensions.md)). A 5 000-person
archive exports in about 1 s at 240 MiB.

The ZIP leaves the archive, so the photos in it lose where they were taken: the
EXIF GPS block, the XMP location properties (`exif:GPS…`, IPTC city / state /
country / location), the same IPTC fields in their older IIM form, and the place
of a phone motion photo's video (`©xyz`, `loci`) are taken out of each JPEG, PNG,
WebP or AVIF copy, in place, without touching its pixels or its other metadata. `&keep_locations=true` (the export
dialog's "Keep photo locations", off by default) packs them as stored. The
archive's originals never change. A photo whose metadata cannot be changed
safely stays out of the ZIP (so does a photo with metadata after the picture or
a Samsung motion photo's trailer that does not read, and a JPEG with a location in
a segment that is never edited: a comment, another APPn, C2PA's signed block);
the ZIP's comment says which way the export went and names such photos, the dialog
names them too, and "Keep photo locations" includes them. Their GEDCOM records stay,
so importing the export lists those files as missing, ready to be attached.

The file store keeps backend-kit's free-space reserve, `DISK_RESERVE_BYTES`
(plain bytes, 512 MiB by default): below it every upload answers 507
`insufficient_storage` before a byte is written, and `/api/ready` answers
503, so a deploy onto a full disk fails its smoke. Reads keep working; freeing
space is enough to recover. Deleting media, a portrait or a person removes the
files once the database change has committed; an upload whose database write
fails removes the files it had written.

### The map

The Map page draws the places that have coordinates (from the place's Edit or
a GEDCOM import's `MAP`) on raster map tiles the members' browsers load
straight from a tile server: OpenStreetMap's standard tiles by default, used
under the [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/)
(a family archive viewing its own places is light use; the credit and a
"Report a map issue" link always show on the map, the tiles are never
prefetched). Two settings change it, read at the start:

- `MAP_TILE_URL` — an `https://` URL template with a host and `{z}`, `{x}`
  and `{y}`; `{s}` (subdomain) and `{r}` (`@2x` on a high-density screen)
  work too, and no other field; `https://tile.openstreetmap.org/{z}/{x}/{y}.png`
  by default. Point it at your own tile server or a commercial one; a key in
  the URL (`?key=…`, written out) reaches every member's browser. The app
  refuses to start, naming `MAP_TILE_URL` and why, with a URL the map cannot
  use: http (the app's Content Security Policy loads images from `https:`
  only), no host, a user name or password in it, `{z}`, `{x}` or `{y}`
  missing, or any other `{field}`: only these five are allowed (a
  provider's `{token}` or `{apikey}` left unreplaced would stop the map
  from drawing).
- `MAP_TILE_ATTRIBUTION` — the credit shown on the map, as plain text
  (`© OpenStreetMap contributors` by default); its "OpenStreetMap" links to the
  OSM copyright page. Keep the OSM credit for any tiles made from OSM data.

A photo's own EXIF GPS is read once into the archive (at upload and import;
the photos stored before are read once in the background after the upgrade)
and shown only on the map, as its photos layer; the export rule above is
unchanged.

## Backup and restore

Familyinator does not create, schedule, keep or restore backups: like the other
apps, they are the administrator's job, done with the rest of the host. The
archive is two things, and they are one recovery unit:

- the PostgreSQL database (people, families, events, places, sources, titles,
  dates, links, crops, accounts, settings, name forms);
- the photo directory `FAMILY_FILES_HOST_DIR` (by default `./family-files` next
  to the compose file; the original photos and scans, their WebP copies and the
  portraits). It is the only copy of the originals.

The `data-secrets` Docker volume (mounted at `/app/data-secrets`) holds the
installation's two secrets, each made once and kept for good. Back the volume up
too, apart from the database, and back it up again after a key rotation:

- `keyring.json`, the keyring each account's ntfy access token is encrypted with
  (`DATA_ENCRYPTION_KEYRING_FILE`), made by the first migration step. A database
  restored without its keyring cannot read those tokens back: the migration
  steps and the app refuse to start rather than make a new keyring, and the way
  out is restoring the keyring that wrote them.
- `web-push-vapid.key`, the Web Push key, made by the first start. Without it
  the app starts with a new key, and every device that had notifications on
  asks for them again on its next visit.

Back both up in the same quiet window (stop the app, or at least make sure no
upload or import runs), and keep the two copies as one named pair. Restore only
a matching pair, with the app stopped: a database newer than its files points at
photos that are not there, and files newer than the database are never shown.
Keep the copies off this host. The deploy host's root disk also holds the
images and other apps.

A GEDCOM / GEDZIP export (Settings → Archive) is a spare copy for other programs,
not a backup. Importing it again gives back the people, families, events,
sources and photos, but not the accounts, members, invites, tree and other
settings, name-form rules or the place structure (the places come back as the
names each event had).

To restore: stop the app, restore the database into PostgreSQL and the
directory into `FAMILY_FILES_HOST_DIR` from the same pair, start the app (it
migrates an older database to its own head), then check `/api/ready`, sign in
and open a few people with photos. Never point an older image at a database a
newer one has migrated; restore the matching backup instead.

One app process serves a database (the compose file runs one): People and the
Dashboard keep the whole archive's summaries in that process and know from its
own commits when the archive changed. A change made in the database by hand, or
a restore, needs an app restart to show there.

## Notifications

The bell and Settings → Notifications are backend-kit's notifications and the
UI kit's pages: an in-app list, and Web Push to each device a member turns it on
for (the browser asks first; on an iPhone or iPad only once the app is added to
the Home Screen), and ntfy. For ntfy each account saves its own topic URL and,
for a protected topic, an access token in Settings → Notifications, ticks ntfy
for the notices it wants there, and can send a test message. The token is
stored encrypted with the keyring and never shown again; the page only says
that one is set.

What it tells is each member's Close family dates, per archive: birthdays,
wedding and death anniversaries on their day (in the app), and one daily digest
per archive (pushed), at the time the member picks ("Time of the day's notices",
09:00 until then) on their Preferences zone. "Remind ahead" (Off, 1, 3 or 7 days)
tells each date that many days before too; like the time, it is the account's,
the same in every archive. Settings → Notifications lists every archive the
member is in with the size of their own Close family there and a link to it on
People. A member whose Close family is empty in an archive is told nothing from
it. A day the app was down past its time is not caught up the next
day.

The server needs nothing set: the first start makes the Web Push key in
`WEB_PUSH_VAPID_KEY_FILE` (the compose file sets `/app/data-secrets/web-push-vapid.key`;
see "Backup and restore"). `WEB_PUSH_VAPID_PRIVATE_KEY` and
`WEB_PUSH_VAPID_SUBJECT` override it (`.env.example`). The migration step makes
the keyring in `DATA_ENCRYPTION_KEYRING_FILE` (the compose file sets
`/app/data-secrets/keyring.json`), under its database lock, for a database that
has never stored an encrypted token; from then on every start needs it.

ntfy topics reach public addresses only. A self-hosted ntfy on your own network
needs `NTFY_ALLOWED_NETWORKS` (CIDRs accepted besides public addresses; plain
`http` only to an IP address in them; loopback only when listed, cloud metadata
endpoints never). `NTFY_BLOCKED_NETWORKS` refuses networks whatever else says.
A bad entry stops the start, naming the variable (`.env.example`).

## Demo instance

`FAMILY_DEMO=1` makes an instance a public demo: one shared account anyone may
sign in with, its data reset on a schedule. Leave it unset (or `0`) everywhere
else; nothing below applies then.

- The sign-in page comes filled in with the shared account (`demo` /
  `familyinator3000`, public on purpose) and offers no sign-up. Every page says
  it is a demo and when the next reset is, in the line above the account.
- The server refuses (403 `demo.disabled`, `params.feature` naming what is
  off): uploads (photos and scans, files for missing media, a GEDCOM import,
  account and workspace pictures); changes to the account (password, email,
  sign-in settings; its sign-ins are not listed, since every visitor shares
  them); new accounts, invites and members; API tokens; deleting a workspace;
  Settings → Instance. Nothing leaves the server: no Web Push, no ntfy (so no
  daily digest, which is pushed), and their settings are off; the Close family
  dates still reach the bell. The app's controls
  say so before anyone tries. Everything else works: people, families,
  events, places, sources, the tree, the map, the GEDCOM export.
- `FAMILY_DEMO_RESET_MINUTES` (60) is how often the operator resets the data,
  counted from midnight UTC; it must divide a day (30, 60, 120, …), or the
  app refuses to start. The app only shows the time: the operator's
  scheduler runs the reset at those times.
- `GET /api/demo` (public) answers `enabled`, and on a demo `reset_minutes`,
  `next_reset_at`, the shared account and the `credits` for the demo's data.

The data is two families of people who died long ago, from Wikidata (CC0;
`backend/scripts/demo/NOTICE`): Lesia Ukrainka's, the Kosaches and the
Drahomanovs (Ukrainian names, patronymics on, Home person Lesia Ukrainka), and
the Roosevelts (English names, patronymics off, Home person Eleanor), each
fact citing the person's Wikidata item. To load it, and again on every
reset:

```bash
docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_reset
```

It refuses unless `FAMILY_DEMO=1` and refuses a database with any account but
`demo`, so it never wipes a real archive. It deletes everything, makes the
`demo` account (no instance admin) with a password nobody knows, loads the
seed through the app's own API and only then sets the public password: while
it runs (about half a minute) the demo takes no sign-in. Schedule it at the
times the app announces, every `FAMILY_DEMO_RESET_MINUTES` from midnight UTC,
e.g. hourly with cron:

```cron
0 * * * * cd /srv/family-demo && docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_reset
```

Portraits: for each person whose Wikidata item names one (or who has one
chosen by hand in the seed's `portrait_overrides`, which wins over the item's;
the choices and their licences are listed in `backend/scripts/demo/NOTICE`),
Wikimedia Commons' 800-pixel rendering, public-domain and CC0 files only,
fetched once on the
demo's host into `FAMILY_DEMO_PHOTOS_DIR` (a persistent directory; mount it
into the container, e.g. `./demo-photos:/app/demo-photos`, owned by
10001:10001):

```bash
docker compose exec -T app /app/backend/.venv/bin/python -m scripts.demo_photos
```

One request a second under a User-Agent naming this project; a file under
another licence is skipped with the reason (`<key>.refused`), one Commons no
longer has is remembered (`<key>.missing`), and an unexpected answer stops the
run (exit 1) keeping what it has: run it again to resume. Every reset then
adds each cached portrait to its person, with its author, licence and source
page as the photo's description; the reset never fetches. Without the
directory the demo has no portraits. The pictures are never committed.

`python -m scripts.demo.build_seed` rebuilds the seed from the Wikidata
revisions it pins (`--refresh` reads the latest ones); see its docstring.

## Managed releases

The pinned `ci-kit` workflow builds and tests the exact commit against a
disposable PostgreSQL database. It then sets `AUTO_MIGRATE=0`, runs the
read-only `migration-preflight` and one-shot `migrate` services, starts the
long-running app, and verifies `/api/ready` plus the declarative smoke
contract.

The managed deploy requires an established deploy-state with
`APP_DEPLOY_STATUS=ready` and enforces immutable
`backend/db/migrations/versions` history in both the release gate and the
locked production deploy.

A release is a `<version>` tag (`X.Y.Z` or `X.Y.Z-rc.N`, optionally with a `v`
prefix) on the deployed tip of `main`. `deploy.yml` deploys it like a push, so
`/api/version` reports the exact version, and `build.yml` hands it to ci-kit's
`public-release.yml`, which waits until production runs that commit, gates and
scans the image and publishes `:<version>` ("Choosing an image"). The commit
must carry the release's dated heading in `CHANGELOG.md`
(`## <version> — YYYY-MM-DD`, renamed from `## Unreleased`), or the release is
refused. A tag on anything but the deployed tip fails; the fix is a new tag on
the new tip, never a retry.

### Choosing an image

Images are published to `gitea.misaka.ai/inator3000/familyinator3000`:

- `:<version>`, for example `:0.1.0` or `:0.2.0-rc.1`, is one release and
  never changes. Pin this in `APP_IMAGE`, and change it when you decide to
  upgrade. A release candidate is published the same way, under its own
  version, and under no other tag, so it never moves `:latest`.
- `:latest` is the newest stable release (a source build names its local image
  `:latest`, as before). It moves when a new stable version is published, so
  `docker compose pull` can upgrade you, including through migrations you
  cannot undo. Use it only if that is what you want.
- `:sha-<40-character-commit>` (an untagged build, which calls itself
  `<nearest release>+<commits since it>.g<sha>`) and
  `:sha-<40-character-commit>-<version>` (the maintainer's deploy of a release
  tag) come from the maintainer's own deploys. The registry keeps only the
  newest of them, so a pinned `sha-` tag, and its `@sha256:...`
  digest, stops being pullable. Do not pin them.

A release image is published only after production runs that exact commit:
the release workflow gates the image it built on a fresh PostgreSQL database
(migration preflight, migrate, preflight again), starts it with an empty file
store, signs a test account in against it, scans it, and only then pushes
`:<version>` (and `:latest` for a stable version). Its OCI title, description
and source name Familyinator3000 and this repository. Before any upgrade, read
the new version's section in `CHANGELOG.md` and back up the database and the
file store ("Backup and restore").

## Local verification

The checks pull-request CI runs, from the pinned `ci-kit` (`CI_KIT_ROOT` is a
checkout of `inator3000/ci-kit` at the revision the workflows pin):

```bash
cd backend
uv sync --locked --extra dev
uv run ruff check app db scripts tests
uv run ruff format --check app db scripts tests
uv run pytest
uv lock --check

cd ../frontend
npm ci
npx biome ci .
npm run typecheck
npm test
CI_KIT_ROOT=/path/to/ci-kit npm run api:check
npm run build
npm audit
npm run knip
```

CI also checks the frontend bundle budget after the build and audits the
backend's locked dependencies with `pip-audit`. The release gate, on pull
requests and deploys, migrates disposable databases on the PostgreSQL major
production runs: fresh, repeated, in parallel, and through a failed migration
that must roll back and then succeed. It then runs the suite's PostgreSQL leg
(the tests with `postgresql` in their id). Locally that leg runs with
`INATOR_TEST_POSTGRES_URL=postgresql+asyncpg://user:password@host/postgres`,
a server the user may create databases on: each test gets its own database,
dropped afterwards. Without the variable those tests are skipped.

Each SQLite test builds its schema in a file under the temporary directory, so
the suite's speed follows that disk: a `TMPDIR` on a copy-on-write or synced
file system (ZFS) takes several times longer than `TMPDIR=/tmp uv run pytest`
on tmpfs.

`backend/uv.lock` holds only releases at least 3 days old, transitive ones
included (`[tool.uv] exclude-newer = "3 days"`, the age Renovate waits for
the releases it proposes); `inator-backend-kit` is exempt.

## Self-hosted network boundary

Compose binds the app port to loopback by default and restarts the app until it
is stopped (`APP_RESTART_POLICY`), so a failing startup migration is retried on
every restart; `docker compose logs app` shows why. Set `APP_BIND_ADDRESS=0.0.0.0` only for an
intentional direct/LAN exposure. `FORWARDED_ALLOW_IPS` trusts loopback and the
default Docker bridge range; narrow it to the exact reverse-proxy address/CIDR
when possible. The proxy must append or replace client-supplied
`X-Forwarded-For`; never use `*` on an externally reachable app port.

## Code format

The fleet formats one way and the rules live in `ci-kit`: Ruff 0.16.8 for Python and
Biome 2.5.14 for the frontend. Enable the shared pre-commit hook once per clone:

```bash
git config core.hooksPath .githooks
```

It formats staged files, and refuses a commit whose compiled `.vue` render code changed.
