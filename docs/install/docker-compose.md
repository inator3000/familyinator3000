# Install with Docker Compose

This page takes you from an empty directory to a running app and its first
account, in four steps.

::: tip The setup script does all of this
[Quick start](./quick-start): `install.sh` asks for the address, the port,
the photo directory and the database, generates the secrets, writes the two
files, starts the app and creates the first account.
:::

::: info Before you start
Check the [requirements](./requirements): you need Docker with Compose v2 and
an empty PostgreSQL 16+ database with a UTF-8 locale.
:::

## 1. Get the Compose file

Put `docker-compose.yml` and `.env.example` (saved as `.env`) from the
release tag in a directory of their own:

```bash
mkdir familyinator && cd familyinator
curl -LO https://raw.githubusercontent.com/inator3000/familyinator3000/1.0.0/docker-compose.yml
curl -L -o .env https://raw.githubusercontent.com/inator3000/familyinator3000/1.0.0/.env.example
```

## 2. Fill in `.env`

```dotenv
APP_IMAGE=ghcr.io/inator3000/familyinator3000:1.0.0
DATABASE_URL=postgresql+asyncpg://familyinator:secret@db.example.lan:5432/familyinator
JWT_SECRET=          # openssl rand -hex 32
BOOTSTRAP_CODE=      # openssl rand -hex 16; the first account registers with it
BROWSER_SESSION_PUBLIC_ORIGIN=https://family.example.com
```

| Setting | What to put there |
| --- | --- |
| `APP_IMAGE` | The image and its version. Pin a version; see [Upgrading](./upgrading#choosing-an-image) |
| `DATABASE_URL` | `postgresql+asyncpg://<user>:<password>@<host>:5432/<database>`. With the [bundled PostgreSQL](./requirements#no-postgresql-yet) the host is `db` |
| `JWT_SECRET` | At least 32 bytes (`openssl rand -hex 32`), or the app refuses to start |
| `BOOTSTRAP_CODE` | The setup code the first account registers with (`openssl rand -hex 16`) |
| `BROWSER_SESSION_PUBLIC_ORIGIN` | The exact origin browsers use, such as `https://family.example.com`. The app refuses to start without it |

Every other setting has a default; they are all in
[Configuration](../reference/configuration).

## 3. Start it

```bash
docker compose up -d
docker compose logs -f app   # migrations run, then "Application startup complete"
```

The app is then on **port 9100** of the host (`APP_PORT` moves it), bound to
`127.0.0.1` (`APP_BIND_ADDRESS`). `/api/ready` answers 200 once it is up. Put a
[reverse proxy](./reverse-proxy) with HTTPS in front of it.

Compose also makes two places your data lives in:

| Where | What | Back it up? |
| --- | --- | --- |
| `./family-files` next to the Compose file | Photos, scans and portraits | Yes, with the database |
| The `data-secrets` volume | The Web Push key and the keyring of the ntfy tokens | Yes, apart from the database |

See [Backup and restore](./backup-and-restore).

::: details What happens on start
The app waits for PostgreSQL, takes a database advisory lock, runs the
migrations (`AUTO_MIGRATE=1`, the default), checks the schema and starts the
API. Two app starts never migrate at once, and a failed migration keeps the
API from starting; it is retried on the next restart. `docker compose logs
app` shows each step.

The container runs read-only as `10001:10001` without capabilities. Compose
starts only its small launcher as root, so it can hand the photo directory to
that user (Docker creates a missing directory as `root`); no `chown` by hand
is needed.
:::

## 4. Create the first account

Against an empty database the app refuses to start until `BOOTSTRAP_CODE` is
set.

1. Open your origin and go to the **Register** page. It asks for the setup
   code instead of an invite.
2. Enter the `BOOTSTRAP_CODE` and create your account. The first account is
   the instance admin.
3. Remove `BOOTSTRAP_CODE` from `.env`. Once an account exists it is ignored,
   and the app logs one warning while it is still set.

Or create it from the command line instead of steps 1–2. That account is
the admin too, and the setup code opens nothing afterwards:

```sh
docker compose exec app /app/backend/.venv/bin/python -m inator_backend_kit.accounts \
  app.main:auth create --username anna
```

It asks for the password twice ([Accounts from the command line](../administration/accounts#from-the-command-line)).

Every new account starts with an empty archive of its own. Add yourself as
the first person and choose **This is me**, so the app knows whose family it
is, or [import a GEDCOM file](../guides/import-gedcom). Next, invite the people you share with:
[Accounts and invites](../administration/accounts). To sign in through
Authentik or another OpenID Connect provider, see
[Sign-in and single sign-on](./sign-in).

## Trying it on a LAN without HTTPS

For a quick test on your home network, without a proxy or a certificate, set
these in `.env`:

```dotenv
APP_BIND_ADDRESS=0.0.0.0
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.1.20:9100
BROWSER_SESSION_ALLOW_INSECURE=1
```

::: warning
The origin must be exactly the address in the browser's address bar, port
included, or sign-in fails. Public HTTP origins are refused at start: only
local and LAN hosts are accepted in this mode. Web Push does not work without
HTTPS.
:::

## Building from source

The default `docker-compose.yml` only runs an image. A source build adds
`docker-compose.build.yml`:

```bash
git clone https://github.com/inator3000/familyinator3000.git && cd familyinator3000
cp .env.example .env   # and edit it as above, without APP_IMAGE
export REGISTRY_USER=your-user
export REGISTRY_PASSWORD=your-package-read-token
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

The build starts from the project's base images (`Dockerfile.dev`) and
installs two shared packages, `@inator/ui-kit` (npm) and
`inator-backend-kit` (Python), from the project's package registry. It
passes the registry credentials as Docker build secrets and fails without
them. Until the registry reads anonymously, use the published image.

After a source build, `docker compose logs` and `ps` need only the runtime
file; an upgrade is a rebuild of the new source with the same command.

For development without Docker, see [Development](../reference/development).
