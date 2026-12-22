# Quick start with the setup script

The setup script, `install.sh`, asks a few questions, writes `.env` and
`docker-compose.yml` to its own directory, starts the app and creates the
first account. It only requires Docker with Compose v2.

To set up the app manually instead, follow [Docker Compose](./docker-compose).

## Download and run the script

```bash
mkdir familyinator && cd familyinator
curl -fsSLO https://raw.githubusercontent.com/inator3000/familyinator3000/v1.0.0/install.sh
sh install.sh
```

It is a plain shell script of about 1,000 lines with comments; you can [read it on GitHub](https://github.com/inator3000/familyinator3000/blob/v1.0.0/install.sh)
before you run it.
`curl -fsSL … | sh` also works; it runs the script without saving a copy you can check.

## Questions

Each question shows a default value; press Enter to accept it.

| Question | Setting |
| --- | --- |
| **Address**: the URL people open in the browser, such as `https://family.example.com` | `BROWSER_SESSION_PUBLIC_ORIGIN`. An `http://` address (a test on your own network) also sets `BROWSER_SESSION_ALLOW_INSECURE=1` |
| **Other addresses**: more addresses people open, comma-separated, such as a second local network address; Enter for none, `-` to remove them on a re-run | `BROWSER_SESSION_ALLOWED_ORIGINS` ([Troubleshooting](./troubleshooting#keep-this-address-as-well)) |
| **Listen address**: `127.0.0.1` when a [reverse proxy](./reverse-proxy) on the same machine forwards to the app, `0.0.0.0` to listen on all interfaces | `APP_BIND_ADDRESS` |
| **Port**, 9100 by default | `APP_PORT` |
| **Directory** for photos and scans, `./family-files` by default | `FAMILY_FILES_HOST_DIR` ([Photos and storage](./storage)) |
| **Database**: `bundled` runs PostgreSQL next to the app; `external` asks for the URL of an empty database on your own server ([Requirements](./requirements#the-database)) | `DATABASE_URL` |

The script then offers to start the app (`docker compose up -d`), waits
until `/api/ready` responds, and asks for the first account's username and
password (the password is entered twice and is not displayed). This account
becomes the instance admin. The script creates it with the app's
[account command](../administration/accounts#from-the-command-line), which
applies the same rules as the **Register** page. The password is passed to
the command on stdin, so it never appears in the process list. Finally, the
script removes `BOOTSTRAP_CODE` from `.env` and restarts the app.

The script does not ask about optional features. You can add single sign-on
([Sign-in](./sign-in)), ntfy, map tiles and other settings to `.env` later;
see [Configuration](../reference/configuration).

## Files it creates

| File | Contents |
| --- | --- |
| `docker-compose.yml` | The release's own Compose file, unchanged |
| `docker-compose.postgres.yml` | Only with the bundled database: PostgreSQL alongside the app, with its data in the `pgdata` volume ([Requirements](./requirements#no-postgresql-yet)). `COMPOSE_FILE` in `.env` makes Compose read both files |
| `.env` | Your answers and the generated secrets: `JWT_SECRET`, `BOOTSTRAP_CODE` and, with the bundled database, `POSTGRES_PASSWORD`. Readable only by you (mode 600). The script never prints a secret |

`APP_IMAGE` is set to `ghcr.io/inator3000/familyinator3000:1.0.0`, the
version the script was released with. Back up the database, the photo directory, the
`data-secrets` volume and `.env`: [Backup and restore](./backup-and-restore).

## Running it again

Run the script again in the same directory to view or change the settings:

```bash
sh install.sh
```

It shows the current values (with secrets hidden) and asks whether you want
to change any of them. It keeps all secrets and does not modify your data. It
does not change the password of the bundled database, because the database
keeps the password it was created with and the app would no longer be able to
connect. It also does not switch between the bundled and an external
database; to move your data, use [backup and restore](./backup-and-restore).
The script does not upgrade the app; see [Upgrading](./upgrading).

## Non-interactive setup

With `--yes`, the script asks no questions. Each setting is taken from a
command-line option or an environment variable, then from the current `.env`,
then from the default. `sh install.sh --help` lists all options.

```bash
FAMILY_ADMIN_PASSWORD='a long password' \
  sh install.sh --yes --url https://family.example.com --admin alice
```

| Option | Environment | |
| --- | --- | --- |
| `--url URL` | `FAMILY_URL` | The address |
| `--other-urls LIST` | `FAMILY_OTHER_URLS` | Other addresses, comma-separated; `-` for none |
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

The database URL and the password can only be set in the environment,
because command-line options are visible in the process list. Unless both
`--admin` and `FAMILY_ADMIN_PASSWORD` are set, `--yes` does not create an
account. In that case the script explains how to register on the web page
with the setup code; you can also create the account later
[from the command line](../administration/accounts#from-the-command-line).
