# Familyinator3000

A self-hosted family history app: the people in a family, how they are
related, and the events, places, sources and photos that tell their story. The
application is a FastAPI backend with a Vue 3 SPA.

What works today: people with their names in any script, families, events
with genealogical dates, and the screens around them — Home (the home person,
totals, on this day, research to-do), the Tree (a pan / zoom canvas laid out
automatically around a focus person, with a panel to add relatives in place),
People (search across scripts, filters) and each person's page (family
diagram, relatives, events with competing claims). Editing people and events,
places and sources, photos and GEDCOM import / export come next.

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
least 32 bytes, or the app refuses to start), and expose read-only package
credentials while building:

```bash
export REGISTRY_USER=your-gitea-user
export REGISTRY_PASSWORD=your-package-read-token
docker compose -f docker-compose.yml -f docker-compose.build.yml build
docker compose up -d
```

Registration is invite-only. On its first start against an empty database the
app creates one invite, valid for seven days; its code is not written to the
logs. Print it with:

```bash
docker compose exec app /app/backend/.venv/bin/python -m inator_backend_kit.bootstrap_invite
```

Open the Register page, paste the code and create the first account; invite
everyone else from Settings. The command prints the expiry on stderr and exits
1 when no usable invite exists. Until someone has registered, every start
creates a fresh invite when the last one expired unused.

The default `docker-compose.yml` is runtime-only; source builds explicitly add
`docker-compose.build.yml`. For a combined build and startup, use:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

Ordinary `docker compose logs` and `ps` need only the runtime configuration, not
package-registry credentials or build metadata. An update is a rebuild of the
new source with the same two commands.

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

Creating an API token (`POST /api/tokens`) needs the account's current
password as `currentPassword`, next to `name` and `expiresIn`: a token outlives
the browser session that creates it. A wrong password answers 400
`current_password_invalid`, and every attempt spends the client's sign-in budget
(30 a minute). Scripts that mint tokens must send it.

Optional settings, listed with their defaults at the end of `.env.example`:
Swagger UI at `/docs` and ReDoc at `/redoc` are on; `ENABLE_API_DOCS=0`
turns them off (`/openapi.json` is always served). `DB_POOL_SIZE` (5) and
`DB_MAX_OVERFLOW` (5) size the app's database pool;
`DB_STATEMENT_TIMEOUT_SECONDS` (30) and
`DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS` (60) let PostgreSQL cancel a longer
statement and end a session left idle inside a transaction; `0` leaves
PostgreSQL's own setting (no limit by default).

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

A `<version>` tag (`X.Y.Z` or `X.Y.Z-rc.N`, optionally with a `v` prefix) on
the deployed tip of `main` is deployed like a push, so `/api/version` reports
the exact version. No image is published: Familyinator has no public release
workflow yet.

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
