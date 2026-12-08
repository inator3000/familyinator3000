# Upgrading

An upgrade is a new image and a restart. The app migrates its database on
start.

## Before you upgrade

1. Read the new version's section in the
   [changelog](https://github.com/inator3000/familyinator3000/blob/main/CHANGELOG.md).
   It names every migration and says which ones change data.
2. [Back up](./backup-and-restore) the database and the photo directory.

## Upgrade a published image

1. Set the new version in `.env`, for example
   `APP_IMAGE=ghcr.io/inator3000/familyinator3000:1.0.1`.
2. Pull and restart:

```bash
docker compose pull
docker compose up -d
docker compose logs -f app   # the migrations, then "Application startup complete"
```

3. Check `/api/ready` and sign in.

A source build upgrades by building the new source with the same command it
was installed with ([Building from source](./docker-compose#building-from-source)).

## Choosing an image

Images are published to `ghcr.io/inator3000/familyinator3000`.

| Tag | What it is | Pin it? |
| --- | --- | --- |
| `:<version>`, such as `:1.0.0` | One release. It never changes | **Yes.** Change it when you decide to upgrade |
| `:<version>-rc.N` | A release candidate, under its own version only. It never moves `:latest` | Only to test it |
| `:latest` | The newest stable release | No: `docker compose pull` can then upgrade you, through migrations you cannot undo |

A release image is published only after the project's own production runs
that commit, and after a gate on a fresh PostgreSQL database: migration
preflight, migrate, preflight again, a start with an empty photo store, a
test sign-in and a vulnerability scan.

## How migrations run

| `AUTO_MIGRATE` | What happens |
| --- | --- |
| `1` (the default) | The app waits for PostgreSQL, takes a database advisory lock, migrates, checks the schema and only then starts the API. Two starts never migrate at once; a failed migration keeps the API from starting and is retried on the next restart |
| `0` | The app migrates nothing. Run the one-shot steps yourself, below |

With `AUTO_MIGRATE=0`, run the read-only preflight, then the migration, then
start the app:

```bash
docker compose --profile migration run --rm migration-preflight
docker compose --profile migration run --rm migrate
docker compose up -d app
```

Migration waits are set by `MIGRATION_CONNECT_ATTEMPTS`,
`MIGRATION_CONNECT_INTERVAL_SECONDS`, `MIGRATION_LOCK_TIMEOUT_SECONDS` and
`MIGRATION_STATEMENT_LOCK_TIMEOUT_SECONDS`
([Configuration](../reference/configuration#database-and-migrations)).

## Going back

Migrations are not undone by starting an older image. To go back, restore the
backup you made before the upgrade, then start the old version.
