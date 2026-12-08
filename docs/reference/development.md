# Development

How to build, check and release Familyinator from its source. For running it,
see [Install](../install/docker-compose).

## The parts

| Directory | What | Tools |
| --- | --- | --- |
| `backend/` | The API: FastAPI, SQLAlchemy, Alembic migrations | Python 3.15, [uv](https://docs.astral.sh/uv/) |
| `frontend/` | The web app: Vue 3, Vite | Node 26, npm |
| `docs/` | This site: VitePress | Node 26, npm |

Two shared packages, `inator-backend-kit` (Python) and `@inator/ui-kit`
(npm), come from the project's package registry.

## Checks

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

cd ../docs
npm ci
npm run docs:build
npm run docs:check-links
```

CI also checks the frontend bundle budget after the build and audits the
backend's locked dependencies with `pip-audit`.

::: details The PostgreSQL leg and test speed
The release gate, on pull requests and deploys, migrates disposable databases
on the PostgreSQL major production runs: fresh, repeated, in parallel, and
through a failed migration that must roll back and then succeed. It then runs
the tests with `postgresql` in their id.

Locally that leg runs with
`INATOR_TEST_POSTGRES_URL=postgresql+asyncpg://user:password@host/postgres`,
a server the user may create databases on: each test gets its own database,
dropped afterwards. Without the variable those tests are skipped.

Each SQLite test builds its schema in a file under the temporary directory,
so the suite's speed follows that disk: `TMPDIR=/tmp uv run pytest` on tmpfs
is several times faster than a copy-on-write file system such as ZFS.
:::

`backend/uv.lock` holds only releases at least 3 days old, transitive ones
included (`[tool.uv] exclude-newer = "3 days"`, the age Renovate waits for);
`inator-backend-kit` is exempt.

## Code format

The rules live in `ci-kit`: Ruff for Python and Biome for the frontend.
Enable the shared pre-commit hook once per clone:

```bash
git config core.hooksPath .githooks
```

It formats staged files, and refuses a commit whose compiled `.vue` render
code changed.

## The docs site

```bash
cd docs
npm ci
npm run docs:dev     # a local preview with live reload
npm run docs:build   # static files in docs/.vitepress/dist
```

Screenshots live in `docs/public/screenshots/` (WebP, from an instance
loaded with the [demo's data](../administration/public-demo#the-data)).

## Releases

A release is a `<version>` tag (`X.Y.Z` or `X.Y.Z-rc.N`, optionally with a
`v`) on the deployed tip of `main`.

1. `CHANGELOG.md`'s `## Unreleased` becomes `## <version> — YYYY-MM-DD` in
   the commit the tag names; without that heading the release is refused.
2. `deploy.yml` deploys the tag like a push, so `/api/version` reports the
   exact version.
3. `build.yml` hands it to ci-kit's `public-release.yml`, which waits until
   production runs that commit, gates and scans the image, and publishes
   `:<version>` (and `:latest` for a stable version).

A tag on anything but the deployed tip fails; the fix is a new tag on the new
tip, never a retry.

::: details The managed deploy
The pinned `ci-kit` workflow builds and tests the exact commit against a
disposable PostgreSQL database. The deploy then sets `AUTO_MIGRATE=0`, runs
the read-only `migration-preflight` and one-shot `migrate` services, starts
the app, and checks `/api/ready` and the smoke contract. It requires an
established deploy state with `APP_DEPLOY_STATUS=ready`, and refuses a
changed history in `backend/db/migrations/versions`.
:::
