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
[Compose override](#no-postgresql-yet).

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
Save this as `docker-compose.override.yml` next to `docker-compose.yml`
(Compose reads both):

```yaml
services:
  db:
    image: postgres:18
    environment:
      POSTGRES_USER: familyinator
      POSTGRES_DB: familyinator
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}
    volumes:
      # PostgreSQL 18 images keep their data below /var/lib/postgresql
      # (in a directory per major version): mount that, not …/data.
      - pgdata:/var/lib/postgresql
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U familyinator -d familyinator"]
      interval: 5s
      timeout: 5s
      retries: 20
    shm_size: 256m
    restart: unless-stopped
  app:
    depends_on: &db
      db:
        condition: service_healthy
  # The one-off migration steps (AUTO_MIGRATE=0, see Upgrading) need it too.
  migrate:
    depends_on: *db
  migration-preflight:
    depends_on: *db

volumes:
  pgdata:
```

Then set in `.env`:

```dotenv
POSTGRES_PASSWORD=change-me
DATABASE_URL=postgresql+asyncpg://familyinator:change-me@db:5432/familyinator
```

Back up the `pgdata` volume's database like any other: see
[Backup and restore](./backup-and-restore).
