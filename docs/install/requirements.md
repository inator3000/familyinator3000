# Requirements

Familyinator 3000 runs as one Docker container next to a PostgreSQL
database. Before you start, check that you have:

| You need | Why |
| --- | --- |
| **Docker** with Compose v2 | The app ships as a container image with a Compose file |
| **PostgreSQL 16 or newer** | Everything but the photo files lives there. Releases are tested against PostgreSQL 18 |
| **A UTF-8 database locale**, such as `en_US.utf8` | Search folds case beyond ASCII through it ("косач" finds "Косач") |
| **A reverse proxy with HTTPS** | For anything beyond a LAN test (see [Reverse proxy](./reverse-proxy)). Web Push needs HTTPS too |
| About **1 GiB of memory** | The app container's Compose limit |
| **Disk for the photos** | Originals are kept as uploaded, plus two small WebP copies each (see [Photos and storage](./storage)) |

The Compose file runs no database. Either create an empty database on your
own PostgreSQL ([below](#the-database)), or run one next to the app with the
[second Compose file](#no-postgresql-yet).

::: warning Not the C locale
The app refuses to migrate or start on a database created with the `C` or
`POSIX` locale, and says how to recreate it. The `postgres` image's default,
`en_US.utf8`, is right.
:::

## The database

Create a database owned by its own role, for example with `psql` as a
superuser:

```sql
CREATE ROLE familyinator LOGIN PASSWORD 'change-me';
CREATE DATABASE familyinator OWNER familyinator
  TEMPLATE template0 ENCODING 'UTF8' LOCALE 'en_US.utf8';
```

Then point `DATABASE_URL` at it:
`postgresql+asyncpg://familyinator:change-me@db.example.lan:5432/familyinator`.

To move a database created with the `C` or `POSIX` locale:

1. Dump it.
2. Create it again with
   `CREATE DATABASE … TEMPLATE template0 ENCODING 'UTF8' LOCALE 'en_US.utf8'`.
3. Restore the dump, then start the app.

### No PostgreSQL yet

Without a PostgreSQL server of your own, Compose can run one beside the app.
The [setup script](./quick-start) does this by default. By hand, save
`docker-compose.postgres.yml` from the release tag next to
`docker-compose.yml`:

```bash
curl -LO https://raw.githubusercontent.com/inator3000/familyinator3000/1.0.0/docker-compose.postgres.yml
```

<<< @/../docker-compose.postgres.yml

Then set in `.env`, so that Compose reads both files:

```dotenv
COMPOSE_FILE=docker-compose.yml:docker-compose.postgres.yml
POSTGRES_PASSWORD=change-me   # openssl rand -hex 24
DATABASE_URL=postgresql+asyncpg://familyinator:change-me@db:5432/familyinator
```

The database is created with that password on its first start and keeps it:
changing `POSTGRES_PASSWORD` later locks the app out.

Back up the `pgdata` volume's database like any other: see
[Backup and restore](./backup-and-restore).
