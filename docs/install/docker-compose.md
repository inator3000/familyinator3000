# Install with Docker Compose

This page describes how to set up the app and create the first account,
starting from an empty directory, in four steps.

::: tip The setup script automates these steps
[Quick start](./quick-start): `install.sh` asks for the address, the port,
the photo directory and the database, generates the secrets, writes the two
files, starts the app and creates the first account.
:::

::: info Before you start
Check the [requirements](./requirements): you need Docker with Compose v2 and
an empty PostgreSQL 16+ database with a UTF-8 locale.
:::

## 1. Get the Compose file

Download `docker-compose.yml` and `.env.example` (saved as `.env`) from the
release tag into a new directory:

```bash
mkdir familyinator && cd familyinator
curl -LO https://raw.githubusercontent.com/inator3000/familyinator3000/v1.0.0/docker-compose.yml
curl -L -o .env https://raw.githubusercontent.com/inator3000/familyinator3000/v1.0.0/.env.example
```

## 2. Fill in `.env`

```dotenv
APP_IMAGE=ghcr.io/inator3000/familyinator3000:1.0.0
DATABASE_URL=postgresql+asyncpg://familyinator:secret@db.example.lan:5432/familyinator
JWT_SECRET=          # openssl rand -hex 32
BOOTSTRAP_CODE=      # openssl rand -hex 16; used to register the first account
BROWSER_SESSION_PUBLIC_ORIGIN=https://family.example.com
```

| Setting | Value |
| --- | --- |
| `APP_IMAGE` | The image and its version. Use a specific version; see [Upgrading](./upgrading#choosing-an-image) |
| `DATABASE_URL` | `postgresql+asyncpg://<user>:<password>@<host>:5432/<database>`. With the [bundled PostgreSQL](./requirements#no-postgresql-yet) the host is `db` |
| `JWT_SECRET` | At least 32 bytes (`openssl rand -hex 32`); otherwise the app does not start |
| `BOOTSTRAP_CODE` | The setup code used to register the first account (`openssl rand -hex 16`) |
| `BROWSER_SESSION_PUBLIC_ORIGIN` | The exact origin that browsers use, such as `https://family.example.com`. The app does not start without it |

All other settings have defaults; they are listed in
[Configuration](../reference/configuration).

## 3. Start the app

```bash
docker compose up -d
docker compose logs -f app   # migrations run, then "Application startup complete"
```

The app then listens on **port 9100** of the host (change it with
`APP_PORT`), bound to `127.0.0.1` (`APP_BIND_ADDRESS`). `/api/ready` returns
200 once the app is ready. Put a [reverse proxy](./reverse-proxy) with HTTPS
in front of it.

Compose also creates two locations where your data is stored:

| Location | Contents | Back up? |
| --- | --- | --- |
| `./family-files` next to the Compose file | Photos, scans and portraits | Yes, with the database |
| The `data-secrets` volume | The Web Push key and the keyring for ntfy tokens | Yes, with the database |

Back these up together with the database and `.env`:
[Backup and restore](./backup-and-restore).

::: details What happens at startup
The app waits for PostgreSQL, takes a database advisory lock, runs the
migrations (`AUTO_MIGRATE=1`, the default), checks the schema and starts the
API. Two app instances never run migrations at the same time. If a migration
fails, the API does not start, and the migration is retried on the next
restart. `docker compose logs app` shows each step.

The container runs read-only as `10001:10001` without capabilities. Only its
small launcher is started as root, so that it can give that user ownership of
the photo directory (Docker creates a missing directory as `root`). You do not
need to run `chown` yourself.
:::

## 4. Create the first account

With an empty database, the app does not start until `BOOTSTRAP_CODE` is set.

1. Open the app's address and go to the **Register** page. It asks for the
   setup code instead of an invite.
2. Enter the `BOOTSTRAP_CODE` and create your account. The first account is
   the instance admin.
3. Remove `BOOTSTRAP_CODE` from `.env`. Once an account exists, the code is
   ignored, and the app logs a warning while it is still set.

Instead of steps 1–2, you can create the account from the command line. That
account also becomes the admin, and the setup code no longer works after it
is created:

```sh
docker compose exec app /app/backend/.venv/bin/python -m inator_backend_kit.accounts \
  app.main:auth create --username anna
```

It asks for the password twice ([Accounts from the command line](../administration/accounts#from-the-command-line)).

Each new account starts with its own empty archive. Add yourself as the first
person and choose **This is me** to set the home person, or
[import a GEDCOM file](../guides/import-gedcom). Next, invite the people you
want to share the archive with: [Accounts and invites](../administration/accounts). To sign in through
Authentik or another OpenID Connect provider, see
[Sign-in and single sign-on](./sign-in).

## Testing on a local network without HTTPS

For a quick test on your home network without a proxy or a certificate, set
the following in `.env`:

```dotenv
APP_BIND_ADDRESS=0.0.0.0
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.1.20:9100
BROWSER_SESSION_ALLOW_INSECURE=1
```

::: warning
The origin must match the address in the browser's address bar exactly,
including the port; otherwise the sign-in page says which address to open
([Troubleshooting](./troubleshooting)). List other addresses in
`BROWSER_SESSION_ALLOWED_ORIGINS`. The app does not start with a
public HTTP origin: in this mode only localhost and local network addresses
are accepted. Web Push does not work without HTTPS.
:::

## Building from source

The default `docker-compose.yml` only runs a prebuilt image. To build from
source, add `docker-compose.build.yml`:

```bash
git clone https://github.com/inator3000/familyinator3000.git && cd familyinator3000
cp .env.example .env   # and edit it as above, with APP_IMAGE=familyinator3000:local
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

`APP_IMAGE` names the image the build makes. Give it a local name such as
`familyinator3000:local`: without it, the build is named after the published
image, and a later `docker compose pull` would replace your build with it.

The build needs no login or token. It installs the two shared packages,
`@inator3000/ui-kit` from npm and `inator-backend-kit` from PyPI, and starts
from the project's public base images on GHCR (`Dockerfile.dev`):
`ghcr.io/inator3000/python-builder`, `node-builder` and `python-runtime`,
each pinned by digest. They are built from
[inator3000/runtime-images](https://github.com/inator3000/runtime-images),
whose README shows how to check them.

A source build reports the version `0.0.0+local`. To have Settings and
`/api/version` name what you built, set the two values for the build:

```bash
export APP_VERSION=$(git describe --tags --always | sed 's/^v//') APP_REVISION=$(git rev-parse HEAD)
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

After a source build, `docker compose logs` and `ps` only need the runtime
file. To upgrade, rebuild the new source with the same command.

For development without Docker, see [Development](../reference/development).
