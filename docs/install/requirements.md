# Requirements

Familyinator 3000 runs as one Docker container next to a PostgreSQL
database. Before you start, check that you have:

| You need | Why |
| --- | --- |
| **An amd64 (x86-64) machine** | The image is built for amd64 only. It does not run on a Raspberry Pi or another ARM server, and building from source does not help, because the base images are amd64 too |
| **Docker** with Compose v2 | The app ships as a container image with a Compose file |
| **PostgreSQL 16 or newer** | Stores all data except the photo files. Releases are tested against PostgreSQL 18 |
| **A UTF-8 database locale**, such as `en_US.utf8` | Required for case-insensitive search beyond ASCII ("косач" finds "Косач") |
| **A reverse proxy with HTTPS** | Required for anything other than a test on your local network (see [Reverse proxy](./reverse-proxy)). Web Push also requires HTTPS |
| **1 GiB of memory** for the app, 2 GiB for more than about 15,000 people | See [Memory](#memory). PostgreSQL needs its own on top |
| **Disk for the photos** | Each original is stored as uploaded, with two small WebP copies (see [Photos and storage](./storage)) |

The Compose file does not include a database. Either create an empty database
on your own PostgreSQL server ([below](#the-database)), or run PostgreSQL
alongside the app with the [second Compose file](#no-postgresql-yet).

::: warning Not the C locale
The app does not run migrations or start on a database created with the `C`
or `POSIX` locale; the error message explains how to recreate the database.
The default locale of the `postgres` image, `en_US.utf8`, is correct.
:::

## Memory

The Compose file limits the app to 1 GiB (`mem_limit`). This is what it used
with archives of different sizes, without photos and with PostgreSQL counted
separately:

| People | GEDCOM file | Highest use during an import | Highest use while browsing and editing | Memory to give the app |
| --- | --- | --- | --- | --- |
| 5,000 | 2 MB | 283 MB | 343 MB | 1 GiB |
| 10,000 | 4 MB | 381 MB | 547 MB | 1 GiB |
| 20,000 | 8 MB | 726 MB | 925 MB | 1 GiB was enough in the test, with little to spare: 2 GiB |

Larger archives have not been tested in everyday use. To raise the limit, save
this as `docker-compose.override.yml` next to `docker-compose.yml`:

```yaml
services:
  app:
    mem_limit: 2g
```

With the bundled PostgreSQL, also add `:docker-compose.override.yml` to
`COMPOSE_FILE` in `.env`, because Compose reads only the files listed there.
Then run `docker compose up -d`.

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
