# Quick start with the setup script

The setup script, `install.sh`, asks a few questions, writes `.env` and
`docker-compose.yml` into its own directory, starts the app and creates
the first account. It needs Docker with Compose v2 and nothing else.

To set things up by hand instead, follow [Docker Compose](./docker-compose).

## Download, read, run

```bash
mkdir familyinator && cd familyinator
curl -fsSLO https://raw.githubusercontent.com/inator3000/familyinator3000/1.0.0/install.sh
less install.sh
sh install.sh
```

It is a short shell script; read it before you run it.
`curl -fsSL … | sh` works too, but then nobody reads it first.

## What it asks

Every question shows a default; Enter keeps it.

| Question | What it becomes |
| --- | --- |
| **Address**: what people type in the browser, such as `https://family.example.com` | `BROWSER_SESSION_PUBLIC_ORIGIN`. An `http://` address (a test on your own network) also sets `BROWSER_SESSION_ALLOW_INSECURE=1` |
| **Listen address**: `127.0.0.1` when a [reverse proxy](./reverse-proxy) on the same machine forwards to the app, `0.0.0.0` to answer on every interface | `APP_BIND_ADDRESS` |
| **Port**, 9100 by default | `APP_PORT` |
| **Directory** for photos and scans, `./family-files` by default | `FAMILY_FILES_HOST_DIR` ([Photos and storage](./storage)) |
| **Database**: `bundled` runs PostgreSQL next to the app; `external` asks for the URL of an empty database on your own server ([Requirements](./requirements#the-database)) | `DATABASE_URL` |

Then it offers to start the app (`docker compose up -d`), waits until
`/api/ready` answers, and asks for the first account's username and
password (twice, not shown). That account is the instance admin. The script
creates it with the app's
[account command](../administration/accounts#from-the-command-line), which
follows the **Register** page's rules. The password goes to the command on
stdin and never appears in a process list. The script then takes
`BOOTSTRAP_CODE` out of `.env` and restarts the app.

Optional features are not asked: single sign-on ([Sign-in](./sign-in)),
ntfy, the map tiles and the rest go into `.env` later, see
[Configuration](../reference/configuration).

## What it writes

| File | What is in it |
| --- | --- |
| `docker-compose.yml` | The release's own Compose file, unchanged |
| `docker-compose.postgres.yml` | With the bundled database only: PostgreSQL next to the app, its data in the `pgdata` volume ([Requirements](./requirements#no-postgresql-yet)). `COMPOSE_FILE` in `.env` has Compose read both files |
| `.env` | Your answers and the secrets it generated: `JWT_SECRET`, `BOOTSTRAP_CODE` and, with the bundled database, `POSTGRES_PASSWORD`. Readable by you only (mode 600). The script never prints a secret |

`APP_IMAGE` is `ghcr.io/inator3000/familyinator3000:1.0.0`, the version the
script came with. Back up the database, the photo directory and the
`data-secrets` volume: [Backup and restore](./backup-and-restore).

## Running it again

Run it again in the same directory to see the settings or change them:

```bash
sh install.sh
```

It shows the current values (secrets hidden) and asks whether to change any.
It keeps every secret and never touches the data. It refuses to give the
bundled database a new password, because the database keeps the one it was
created with and the app would be locked out. It also refuses to switch between
the bundled and an external database. Moving data is a
[backup and restore](./backup-and-restore). The script does not upgrade;
see [Upgrading](./upgrading).

## Without questions

`--yes` asks nothing: each setting comes from an option or the environment,
then from the current `.env`, then from the default. `sh install.sh --help`
lists them all.

```bash
FAMILY_ADMIN_PASSWORD='a long password' \
  sh install.sh --yes --url https://family.example.com --admin alice
```

| Option | Environment | |
| --- | --- | --- |
| `--url URL` | `FAMILY_URL` | The address |
| `--bind ADDRESS` | `FAMILY_BIND` | The listen address |
| `--port PORT` | `FAMILY_PORT` | The port |
| `--files DIR` | `FAMILY_FILES_HOST_DIR` | The photo directory |
| `--database bundled\|external` | `FAMILY_DATABASE` | The database |
| | `FAMILY_DATABASE_URL` | An external database's URL |
| `--image IMAGE` | `FAMILY_IMAGE` | Another image or version |
| `--admin NAME` | `FAMILY_ADMIN` | The first account's username |
| | `FAMILY_ADMIN_PASSWORD` | Its password |
| `--dir DIR` | | Write into DIR instead of the script's directory |
| `--no-start` | | Write the files only |

The database URL and the password are read from the environment only: as
options they would show in the process list. Without both `--admin` and
`FAMILY_ADMIN_PASSWORD`, `--yes` creates no account. The script then says how
to register on the web page with the setup code, or you can create the account
later [from the command line](../administration/accounts#from-the-command-line).
