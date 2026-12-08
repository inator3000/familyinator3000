# Configuration

Every setting is an environment variable, set in `.env` next to the Compose
file. `.env.example` lists them with their defaults. Only the first table is
required; everything else has a default.

If a value cannot be used, the app does not start, and the log names the
variable.

## Required

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://<user>:<password>@<host>:5432/<database>`. PostgreSQL 16 or newer, UTF-8 locale ([Requirements](../install/requirements)) |
| `JWT_SECRET` | At least 32 bytes (`openssl rand -hex 32`) |
| `BROWSER_SESSION_PUBLIC_ORIGIN` | The exact origin browsers use, such as `https://family.example.com` |
| `BOOTSTRAP_CODE` | Only while the database has no account: the setup code the first account registers with (`openssl rand -hex 16`). Ignored once an account exists |
| `APP_IMAGE` | The image to run, such as `ghcr.io/inator3000/familyinator3000:1.0.0`. Leave it unset for a source build |

## The bundled database

Only with PostgreSQL next to the app ([Requirements](../install/requirements#no-postgresql-yet)).

| Variable | Meaning |
| --- | --- |
| `COMPOSE_FILE` | `docker-compose.yml:docker-compose.postgres.yml`, so Compose reads both files |
| `POSTGRES_PASSWORD` | The database's password, set before its first start. Changing it later locks the app out |

## Network and sign-in

| Variable | Default | Meaning |
| --- | --- | --- |
| `APP_BIND_ADDRESS` | `127.0.0.1` | The host address the app's port listens on. `0.0.0.0` only for an intentional LAN exposure |
| `APP_PORT` | `9100` | The host port the app is published on |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1,172.16.0.0/12` | Addresses whose `X-Forwarded-*` headers are trusted. Narrow it to your proxy |
| `BROWSER_SESSION_ALLOW_INSECURE` | unset | `1` allows a plain-HTTP origin, local and LAN hosts only |
| `CORS_ORIGINS` | unset | Other origins allowed to call the API, comma-separated. The web app needs none |
| `JWT_ACCESS_TTL_MIN` | `10` | Minutes an access token lives; the web app renews it silently |
| `JWT_REFRESH_TTL_DAYS` | `30` | Days a sign-in lasts on a device |
| `JWT_ALGORITHM` | `HS256` | `HS384` or `HS512` are accepted too |
| `INVITE_TTL_DAYS` | `7` | Days an invite made in Settings stays redeemable (whole days, at least 1) |
| `ENABLE_API_DOCS` | on | `0` turns off Swagger UI at `/docs` and ReDoc at `/redoc`. `/openapi.json` is always served |

Single sign-on has its own table: [Sign-in and single sign-on](../install/sign-in#settings).

## Database and migrations

| Variable | Default | Meaning |
| --- | --- | --- |
| `AUTO_MIGRATE` | `1` | Migrate on start. `0` leaves it to the one-shot steps ([Upgrading](../install/upgrading#how-migrations-run)) |
| `MIGRATION_CONNECT_ATTEMPTS` | `30` | Tries to reach PostgreSQL before giving up |
| `MIGRATION_CONNECT_INTERVAL_SECONDS` | `2` | Seconds between those tries |
| `MIGRATION_LOCK_TIMEOUT_SECONDS` | `300` | How long a start waits for another start's migration lock |
| `MIGRATION_STATEMENT_LOCK_TIMEOUT_SECONDS` | unset | A shorter wait for each statement's table lock; a blocked migration then fails (and is rolled back) sooner |
| `DB_POOL_SIZE` | `5` | The app's database connections |
| `DB_MAX_OVERFLOW` | `5` | Extra connections under load |
| `DB_STATEMENT_TIMEOUT_SECONDS` | `30` | PostgreSQL cancels a longer statement. `0` keeps PostgreSQL's own setting |
| `DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS` | `60` | PostgreSQL ends a session left idle inside a transaction. `0` keeps PostgreSQL's own setting |

## Container

| Variable | Default | Meaning |
| --- | --- | --- |
| `APP_RESTART_POLICY` | `unless-stopped` | Compose's restart policy for the app |
| `FAMILY_FILES_HOST_DIR` | `./family-files` | The photo directory on the host ([Photos and storage](../install/storage)) |

Compose sets these inside the container; leave them alone:
`FAMILY_FILES_DIR=/app/family-files`,
`WEB_PUSH_VAPID_KEY_FILE=/app/data-secrets/web-push-vapid.key`,
`DATA_ENCRYPTION_KEYRING_FILE=/app/data-secrets/keyring.json`.

## Photos and uploads

| Variable | Default | Meaning |
| --- | --- | --- |
| `FAMILY_FILE_MAX_BYTES` | `26214400` (25 MiB) | One file |
| `FAMILY_UPLOAD_FILES_MAX` | `10` | Files in one upload |
| `FAMILY_MEDIA_MAX` | `20000` | Photos and documents in one archive |
| `DISK_RESERVE_BYTES` | `536870912` (512 MiB) | Free space every upload leaves on the disk |

## GEDCOM import

| Variable | Default | Meaning |
| --- | --- | --- |
| `FAMILY_IMPORT_MAX_BYTES` | `1073741824` (1 GiB) | The uploaded file or ZIP |
| `FAMILY_IMPORT_GEDCOM_MAX_BYTES` | `67108864` (64 MiB) | The GEDCOM text in it |
| `FAMILY_IMPORT_MAX_ENTRIES` | `20000` | Entries in a ZIP |
| `FAMILY_IMPORT_MAX_LINES` | `2000000` | GEDCOM lines |
| `FAMILY_IMPORT_MAX_RECORDS` | `200000` | GEDCOM records |

A level deeper than 32 or a value longer than 1 MB is refused or cut; each
media file in a ZIP keeps the upload limits above.

## The map

| Variable | Default | Meaning |
| --- | --- | --- |
| `MAP_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | The tile URL template members' browsers load |
| `MAP_TILE_ATTRIBUTION` | `© OpenStreetMap contributors` | The credit on the map, plain text. Its "OpenStreetMap" links to the OSM copyright page |

`MAP_TILE_URL` must be `https://`, with a host, and with `{z}`, `{x}` and
`{y}`. `{s}` (a subdomain) and `{r}` (`@2x` on a high-density screen) are
allowed too, and no other field: a provider's `{token}` left unreplaced would
stop the map from drawing. No user name or password in it. A key in the URL
(`?key=…`, written out) reaches every member's browser. Keep the OSM credit
for any tiles made from OSM data.

## Notifications

Web Push needs nothing set: the first start makes its key.

| Variable | Default | Meaning |
| --- | --- | --- |
| `WEB_PUSH_VAPID_PRIVATE_KEY` | unset | Bring a key of your own instead (`python -m inator_backend_kit.push generate-vapid-keys --subject mailto:ops@example.org`) |
| `WEB_PUSH_VAPID_SUBJECT` | unset | Its contact, such as `mailto:ops@example.org` |
| `NTFY_ALLOWED_NETWORKS` | unset | CIDRs an ntfy topic may reach besides public addresses, for a self-hosted ntfy. Plain `http` only to an IP address in them; loopback only when listed; cloud metadata addresses never |
| `NTFY_BLOCKED_NETWORKS` | unset | CIDRs refused whatever else says, such as your router inside an allowed network |

## Public demo

Never on a real archive. See [Running a public demo](../administration/public-demo).

| Variable | Default | Meaning |
| --- | --- | --- |
| `FAMILY_DEMO` | `0` | `1` makes the instance a public demo |
| `FAMILY_DEMO_RESET_MINUTES` | `60` | How often the operator resets it, counted from midnight UTC. Must divide a day |
| `FAMILY_DEMO_PHOTOS_DIR` | unset | Where the demo's portraits are cached |
