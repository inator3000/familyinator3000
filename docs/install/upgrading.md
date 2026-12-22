# Upgrading

To upgrade, pull a new image and restart the app. The app migrates its
database at startup.

## Before you upgrade

1. Read the new version's section in the
   [changelog](https://github.com/inator3000/familyinator3000/blob/main/CHANGELOG.md).
   It starts with what you will notice, what to do before the upgrade, which
   migrations run and whether the Compose file changed.
2. [Back up](./backup-and-restore#how-to-back-up) the database, the photo
   directory, the `data-secrets` volume and `.env`.

## Upgrade a published image

1. Set the new version in `.env`, for example
   `APP_IMAGE=ghcr.io/inator3000/familyinator3000:1.0.1`.
2. If the changelog says that the Compose file changed, get the new one. It
   replaces the old file; keep your own changes in
   `docker-compose.override.yml`. With the bundled PostgreSQL, do the same for
   `docker-compose.postgres.yml`.

```bash
curl -fsSLO https://raw.githubusercontent.com/inator3000/familyinator3000/v1.0.1/docker-compose.yml
```

3. Pull and restart:

```bash
docker compose pull
docker compose up -d
docker compose logs -f app   # migrations, then "Application startup complete"
```

4. Check `/api/ready` and sign in.

To upgrade a source build, build the new source with the same command you
used to install it ([Building from source](./docker-compose#building-from-source)).

## Choosing an image

Images are published to `ghcr.io/inator3000/familyinator3000`.

| Tag | Description | Use it? |
| --- | --- | --- |
| `:<version>`, such as `:1.0.0` | A single release. It never changes | **Yes.** Change it when you decide to upgrade |
| `:<version>-rc.N` | A release candidate, published only under its own tag. It never updates `:latest` | Only for testing |
| `:latest` | The newest stable release | No: `docker compose pull` could then upgrade the app and run migrations that cannot be undone |

A release image is published only after the project's own production
instance runs that commit, and after a release check on a new PostgreSQL
database: migration preflight, migration, a second preflight, a start with an
empty photo store, a test sign-in and a vulnerability scan.

## How migrations run

| `AUTO_MIGRATE` | What happens |
| --- | --- |
| `1` (the default) | The app waits for PostgreSQL, takes a database advisory lock, runs the migrations, checks the schema and only then starts the API. Two app instances never run migrations at the same time. If a migration fails, the API does not start, and the migration is retried on the next restart |
| `0` | The app does not run migrations. Run the one-off commands below yourself |

With `AUTO_MIGRATE=0`, run the read-only preflight, then the migration, then
start the app:

```bash
docker compose --profile migration run --rm migration-preflight
docker compose --profile migration run --rm migrate
docker compose up -d app
```

Migration timeouts and retries are set by `MIGRATION_CONNECT_ATTEMPTS`,
`MIGRATION_CONNECT_INTERVAL_SECONDS`, `MIGRATION_LOCK_TIMEOUT_SECONDS` and
`MIGRATION_STATEMENT_LOCK_TIMEOUT_SECONDS`
([Configuration](../reference/configuration#database-and-migrations)).

## Downgrading

Starting an older image does not undo migrations. To downgrade,
[restore the backup](./backup-and-restore#how-to-restore) you made before the
upgrade, with the old version in `APP_IMAGE`.
