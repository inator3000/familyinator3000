# Configuration

All settings are environment variables, set in `.env` next to the Compose
file. `.env.example` lists them with their defaults. Only the settings in the
first table are required; all others have defaults.

If a value is invalid, the app does not start, and the log shows which
variable is wrong.

## Required

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://<user>:<password>@<host>:5432/<database>`. PostgreSQL 16 or newer, UTF-8 locale ([Requirements](../install/requirements)) |
| `JWT_SECRET` | At least 32 bytes (`openssl rand -hex 32`) |
| `BROWSER_SESSION_PUBLIC_ORIGIN` | The exact origin that browsers use, such as `https://family.example.com` |
| `BOOTSTRAP_CODE` | Only needed while the database has no accounts: the setup code used to register the first account (`openssl rand -hex 16`). Ignored once an account exists |
| `APP_IMAGE` | The image to run, such as `ghcr.io/inator3000/familyinator3000:1.0.0`. For a source build, a local name such as `familyinator3000:local` ([Building from source](../install/docker-compose#building-from-source)) |

## The bundled database

Only used when PostgreSQL runs alongside the app ([Requirements](../install/requirements#no-postgresql-yet)).

| Variable | Meaning |
| --- | --- |
| `COMPOSE_FILE` | `docker-compose.yml:docker-compose.postgres.yml`, so Compose reads both files |
| `POSTGRES_PASSWORD` | The database password, set before the database is first started. If you change it later, the app can no longer connect |

## Network and sign-in

| Variable | Default | Meaning |
| --- | --- | --- |
| `APP_BIND_ADDRESS` | `127.0.0.1` | The host address the app's port listens on. Use `0.0.0.0` only if you intend to expose the app on your local network |
| `APP_PORT` | `9100` | The host port the app is published on |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1,172.16.0.0/12` | Addresses whose `X-Forwarded-*` headers are trusted. Restrict it to your proxy |
| `BROWSER_SESSION_ALLOW_INSECURE` | unset | `1` allows a plain HTTP origin, for localhost and local network addresses only |
| `BROWSER_SESSION_ALLOWED_ORIGINS` | unset | Other addresses people open, comma-separated, such as `http://10.0.0.5:9100,http://family.local:9100`. Each is checked like `BROWSER_SESSION_PUBLIC_ORIGIN` and keeps its own sign-in; notification links and single sign-on use the main address ([Troubleshooting](../install/troubleshooting#keep-this-address-as-well)) |
| `CORS_ORIGINS` | unset | Other origins allowed to call the API, comma-separated. Not needed for the web app |
| `JWT_ACCESS_TTL_MIN` | `10` | Access token lifetime in minutes; the web app renews tokens automatically |
| `JWT_REFRESH_TTL_DAYS` | `30` | How many days a sign-in on a device lasts |
| `JWT_ALGORITHM` | `HS256` | `HS384` and `HS512` are also accepted |
| `INVITE_TTL_DAYS` | `7` | How many days an invite created in Settings remains valid (whole days, at least 1) |
| `ENABLE_API_DOCS` | on | `0` disables Swagger UI at `/docs` and ReDoc at `/redoc`. `/openapi.json` is always available |

Single sign-on settings are listed separately: [Sign-in and single sign-on](../install/sign-in#settings).

## Database and migrations

| Variable | Default | Meaning |
| --- | --- | --- |
| `AUTO_MIGRATE` | `1` | Run migrations at startup. With `0`, run them manually with the one-off commands ([Upgrading](../install/upgrading#how-migrations-run)) |
| `MIGRATION_CONNECT_ATTEMPTS` | `30` | Number of attempts to connect to PostgreSQL before giving up |
| `MIGRATION_CONNECT_INTERVAL_SECONDS` | `2` | Seconds between connection attempts |
| `MIGRATION_LOCK_TIMEOUT_SECONDS` | `300` | How long an app instance waits for the migration lock held by another instance |
| `MIGRATION_STATEMENT_LOCK_TIMEOUT_SECONDS` | unset | A shorter timeout for each statement's table lock, so that a blocked migration fails (and is rolled back) sooner |
| `DB_POOL_SIZE` | `5` | Number of database connections in the app's pool |
| `DB_MAX_OVERFLOW` | `5` | Additional connections allowed under load |
| `DB_STATEMENT_TIMEOUT_SECONDS` | `30` | PostgreSQL cancels statements that run longer. `0` uses PostgreSQL's own setting |
| `DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS` | `60` | PostgreSQL ends sessions that stay idle inside a transaction for longer. `0` uses PostgreSQL's own setting |

## Container

| Variable | Default | Meaning |
| --- | --- | --- |
| `APP_RESTART_POLICY` | `unless-stopped` | The Compose restart policy for the app |
| `FAMILY_FILES_HOST_DIR` | `./family-files` | The photo directory on the host ([Photos and storage](../install/storage)) |

Compose sets the following inside the container; do not change them:
`FAMILY_FILES_DIR=/app/family-files`,
`WEB_PUSH_VAPID_KEY_FILE=/app/data-secrets/web-push-vapid.key`,
`DATA_ENCRYPTION_KEYRING_FILE=/app/data-secrets/keyring.json`.

## Photos and uploads

| Variable | Default | Meaning |
| --- | --- | --- |
| `FAMILY_FILE_MAX_BYTES` | `26214400` (25 MiB) | Maximum size of one file |
| `FAMILY_UPLOAD_FILES_MAX` | `10` | Maximum number of files in one upload |
| `FAMILY_MEDIA_MAX` | `20000` | Maximum number of photos and documents in one archive |
| `DISK_RESERVE_BYTES` | `536870912` (512 MiB) | Minimum free disk space; uploads are rejected below it |

## GEDCOM import

| Variable | Default | Meaning |
| --- | --- | --- |
| `FAMILY_IMPORT_MAX_BYTES` | `1073741824` (1 GiB) | Maximum size of the uploaded file or ZIP. While one of more than about 100 MB is uploaded and read, other uploads wait for it, and are refused with `503` after 30 seconds |
| `FAMILY_IMPORT_GEDCOM_MAX_BYTES` | `67108864` (64 MiB) | Maximum size of the GEDCOM text in the upload |
| `FAMILY_IMPORT_MAX_ENTRIES` | `20000` | Maximum number of entries in a ZIP |
| `FAMILY_IMPORT_MAX_LINES` | `1000000` | Maximum number of GEDCOM lines. Reading a file at the default takes up to about 900 MB, so raise the memory limit of the container (`mem_limit` in the Compose file) with it |
| `FAMILY_IMPORT_MAX_RECORDS` | `200000` | Maximum number of GEDCOM records |

Lines nested deeper than level 32 or values longer than 1 MB are rejected
or truncated; each media file in a ZIP is subject to the upload limits
above.

## The map

| Variable | Default | Meaning |
| --- | --- | --- |
| `MAP_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | The URL template that members' browsers load tiles from |
| `MAP_TILE_ATTRIBUTION` | `© OpenStreetMap contributors` | The attribution shown on the map, as plain text. The word "OpenStreetMap" links to the OSM copyright page |

`MAP_TILE_URL` must be an `https://` URL with a host, and must contain
`{z}`, `{x}` and `{y}`. `{s}` (a subdomain) and `{r}` (`@2x` on a
high-density screen) are also allowed, but no other placeholders: a
provider's `{token}` placeholder that is not replaced would prevent the map
from loading. The URL must not contain a username or password. An API key in
the URL (`?key=…`, written out in full) is sent to every member's browser.
Keep the OSM attribution for any tiles based on OSM data.

## Notifications

Web Push needs no configuration: the key is created on first start.

| Variable | Default | Meaning |
| --- | --- | --- |
| `WEB_PUSH_VAPID_PRIVATE_KEY` | unset | Use your own key instead (`python -m inator_backend_kit.push generate-vapid-keys --subject mailto:ops@example.org`) |
| `WEB_PUSH_VAPID_SUBJECT` | unset | The contact for that key, such as `mailto:ops@example.org` |
| `NTFY_ALLOWED_NETWORKS` | unset | CIDRs that ntfy topic URLs may point to in addition to public addresses, for a self-hosted ntfy server. Plain `http` is only allowed for an IP address in these networks; loopback only if listed; cloud metadata addresses are never allowed |
| `NTFY_BLOCKED_NETWORKS` | unset | CIDRs that are always blocked, regardless of other settings, such as your router within an allowed network |

## Public demo

Never enable this on an instance with real data. See [Running a public demo](../administration/public-demo).

| Variable | Default | Meaning |
| --- | --- | --- |
| `FAMILY_DEMO` | `0` | `1` makes the instance a public demo |
| `FAMILY_DEMO_RESET_MINUTES` | `60` | How often the demo is reset by the operator's scheduler, counted from midnight UTC. Must divide evenly into a day |
| `FAMILY_DEMO_PHOTOS_DIR` | unset | The directory where the demo portraits are cached |
