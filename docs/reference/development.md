# Development

This page describes how to build, test and release Familyinator from source.
To install and run it, see [Install](../install/docker-compose).

## Project structure

| Directory | Contents | Tools |
| --- | --- | --- |
| `backend/` | The API: FastAPI, SQLAlchemy, Alembic migrations | Python 3.15, [uv](https://docs.astral.sh/uv/) |
| `frontend/` | The web app: Vue 3, Vite | Node 26, npm |
| `docs/` | This site: VitePress | Node 26, npm |

Two shared packages, `@inator3000/ui-kit` from npm and `inator-backend-kit`
from PyPI, install like any other dependency: no registry setting or token.

## Checks

Everything here runs from a clone of this repository; nothing needs a private
one. CI runs the same checks on pull requests:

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
npm run api:check
npm run build
npm audit
npm run knip

cd ../docs
npm ci
npm run docs:build
npm run docs:check-links
```

- `api:check` writes the API schema (`docs/openapi.json`) and the frontend's
  types again and fails if git then shows a difference: commit what it wrote.
- `npm audit` can fail on an advisory published after your branch started. That
  is not your change; say so in the pull request.

CI has two more checks. The frontend's size limit also applies to your
`npm run build`. The audit of the backend's locked dependencies with
`pip-audit` runs only in CI, with exceptions kept in `ci-kit`, the project's
private CI repository.

::: details PostgreSQL tests and test speed
On pull requests and deploys, the release check runs migrations on
disposable databases using the PostgreSQL major version that production
uses: on a new database, repeatedly, in parallel, and through a failed
migration that must roll back and then succeed. It then runs the tests that
have `postgresql` in their ID.

To run these tests locally, set
`INATOR_TEST_POSTGRES_URL=postgresql+asyncpg://user:password@host/postgres`
to a server where the user can create databases. Each test gets its own
database, which is dropped afterwards. Without this variable, these tests are
skipped.

Each SQLite test creates its schema in a file in the temporary directory, so
the speed of the test suite depends on that disk: `TMPDIR=/tmp uv run pytest`
on tmpfs is several times faster than on a copy-on-write file system such as
ZFS.
:::

`backend/uv.lock` only contains releases that are at least 3 days old,
including transitive dependencies (`[tool.uv] exclude-newer = "3 days"`,
the same delay that Renovate uses); `inator-backend-kit` is exempt.

## Code format

Ruff formats Python and Biome the frontend; both configurations are in this
repository. Enable the shared pre-commit hook once in each clone:

```bash
git config core.hooksPath .githooks
```

It formats staged files and rejects a commit if the compiled render code of
a `.vue` file has changed.

## The docs site

```bash
cd docs
npm ci
npm run docs:dev     # a local preview with live reload
npm run docs:build   # static files in docs/.vitepress/dist
```

Screenshots are stored in `docs/public/screenshots/` (WebP), one set per
example family: `roosevelt/` (the default) and `kosach/`; the Examples switch
above a page's first screenshot chooses between them. Pages show them with
`<Shot name="desktop-tree" />` (`only="kosach"` and a `note` for a feature one
family lacks). `docs/screenshots/shoot.sh` re-shoots both sets from the
[demo data](../administration/public-demo#the-data) in a throwaway local
instance; its header lists what it needs.

## Releases

A release is a `vX.Y.Z` tag (`vX.Y.Z-rc.N` for a release candidate) on the
deployed head of `main`, whose `backend/pyproject.toml` has the same
`version`.

1. In the tagged commit, the `## Unreleased` heading in `CHANGELOG.md` must
   be renamed to `## X.Y.Z — YYYY-MM-DD`; without that heading, the
   release fails. Every `vX.Y.Z` URL in `README.md` and `docs/install/`
   (the download links and the links to read `install.sh` on GitHub), the
   image tag there, and `APP_VERSION` in `install.sh` name the new version.
   The section starts with a short part for users: what they will notice, what
   to do before the upgrade, which migrations run, and whether the Compose file
   changed.
2. `deploy.yml` deploys the tag in the same way as a push, so `/api/version`
   reports the exact version.
3. `build.yml` passes it to ci-kit's `public-release.yml`, which waits until
   production runs that commit, checks and scans the image, and publishes it
   to the project's own registry.
4. The tag reaches the GitHub repository with `main`. There,
   `.github/workflows/release.yml` checks that the tag names a commit on
   `main` and the version in `pyproject.toml`, builds the `runtime` stage of
   `Dockerfile.dev` for linux/amd64, pushes
   `ghcr.io/inator3000/familyinator3000:X.Y.Z` (and `latest` for the newest
   stable release), checks that the pushed image reports the version, attests
   its build provenance, and makes the GitHub release: the changelog section
   as its notes, and the tag's Compose files, `.env.example` (as
   `env.example`) and `install.sh` as its files. It runs no tests: every
   check ran on the project's CI against the same commit.

Anyone can check a published image against its attestation:

```bash
gh attestation verify oci://ghcr.io/inator3000/familyinator3000:1.0.0 --owner inator3000
```

A tag on any commit other than the deployed head fails. To fix this, create
a new tag on the new head instead of retrying.

::: details The managed deploy
The pinned `ci-kit` workflow builds and tests the exact commit against a
disposable PostgreSQL database. The deploy then sets `AUTO_MIGRATE=0`, runs
the read-only `migration-preflight` and one-off `migrate` services, starts
the app, and checks `/api/ready` and the smoke tests. It requires an
existing deploy state with `APP_DEPLOY_STATUS=ready`, and fails if the
history in `backend/db/migrations/versions` has been changed.
:::
