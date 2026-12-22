# Requirements

Familyinator 3000 runs as one Docker container next to a PostgreSQL
database. Before you start, check that you have:

| You need | Why |
| --- | --- |
| **Docker** with Compose v2 | The app ships as a container image with a Compose file |
| **PostgreSQL 16 or newer** | Stores all data except the photo files. Releases are tested against PostgreSQL 18 |
| **A UTF-8 database locale**, such as `en_US.utf8` | Required for case-insensitive search beyond ASCII ("косач" finds "Косач") |
| **A reverse proxy with HTTPS** | Required for anything other than a test on your local network (see [Reverse proxy](./reverse-proxy)). Web Push also requires HTTPS |
| About **1 GiB of memory** | The memory limit of the app container in the Compose file |
| **Disk for the photos** | Each original is stored as uploaded, with two small WebP copies (see [Photos and storage](./storage)) |

The Compose file does not include a database. Either create an empty database
on your own PostgreSQL server ([below](#the-database)), or run PostgreSQL
alongside the app with the [second Compose file](#no-postgresql-yet).

::: warning Not the C locale
The app does not run migrations or start on a database created with the `C`
or `POSIX` locale; the error message explains how to recreate the database.
The default locale of the `postgres` image, `en_US.utf8`, is correct.
:::

## The database

Create a dedicated role and a database owned by it, for example with `psql`
as a superuser:

```sql
CREATE ROLE familyinator LOGIN PASSWORD 'change-me';
CREATE DATABASE familyinator OWNER familyinator
  TEMPLATE template0 ENCODING 'UTF8' LOCALE 'en_US.utf8';
```

Then set `DATABASE_URL` to this database:
`postgresql+asyncpg://familyinator:change-me@db.example.lan:5432/familyinator`.

To move a database created with the `C` or `POSIX` locale:

1. Dump it.
2. Create it again with
   `CREATE DATABASE … TEMPLATE template0 ENCODING 'UTF8' LOCALE 'en_US.utf8'`.
3. Restore the dump, then start the app.

### No PostgreSQL yet

If you do not have a PostgreSQL server, Compose can run one alongside the app.
The [setup script](./quick-start) does this by default. To set it up
manually, save `docker-compose.postgres.yml` from the release tag next to
`docker-compose.yml`:

```bash
curl -LO https://raw.githubusercontent.com/inator3000/familyinator3000/v1.0.0/docker-compose.postgres.yml
```

<<< @/../docker-compose.postgres.yml

Then add the following to `.env` so that Compose reads both files:

```dotenv
COMPOSE_FILE=docker-compose.yml:docker-compose.postgres.yml
POSTGRES_PASSWORD=change-me   # openssl rand -hex 24
DATABASE_URL=postgresql+asyncpg://familyinator:change-me@db:5432/familyinator
```

The database is created with this password on first start and keeps it. If
you change `POSTGRES_PASSWORD` later, the app can no longer connect to the
database.

The database is in the `pgdata` volume. Back it up together with the photo
directory, the `data-secrets` volume and `.env`:
[Backup and restore](./backup-and-restore).
