# Backup and restore

Familyinator does not create, schedule, store or restore backups. This page
lists what to back up and gives the commands for a backup and for a restore,
on the same server or a new one.

## What to back up

| Item | Location | Contents |
| --- | --- | --- |
| **The database** | The `pgdata` volume with the bundled PostgreSQL, otherwise your own server | People, families, events, places, sources, citations, accounts, settings, name forms, photo titles and crops |
| **The photo directory** | `FAMILY_FILES_HOST_DIR`, by default `./family-files` | The originals of all photos and scans, their WebP copies and the portraits. This is the only copy of the originals |
| **The `data-secrets` volume** | Docker volume, `/app/data-secrets` in the container | Two files that are created once and never replaced (see below) |
| **`.env`** | Next to `docker-compose.yml` | The app's address and version, the database password, `JWT_SECRET`, and what you added yourself, such as the single sign-on secret |

The database and the photo directory must come from the **same backup**: a
database newer than the files refers to photos that do not exist, and files
newer than the database are never shown.

The `data-secrets` volume contains:

| File | Created by | If it is lost |
| --- | --- | --- |
| `keyring.json` | The first migration | The ntfy access tokens in the database cannot be decrypted. The app refuses to start rather than create a new keyring, even if nobody uses ntfy. Restore the keyring, or [erase the tokens](#if-keyring-json-is-lost) |
| `web-push-vapid.key` | The first start | The app creates a new key, and each device that had notifications enabled asks for permission again on its next visit |

::: tip A GEDCOM export is not a backup
An export (Settings → Archive) is a copy for use in other programs.
Importing it again restores the people, families, events, sources and
photos, but not the accounts, members, invites, tree and other settings,
name forms or the place hierarchy: places are restored as the place names
recorded on each event.
:::

## How to back up

The commands are for the bundled PostgreSQL, which the
[setup script](./quick-start) installs by default. With
[your own PostgreSQL](#with-your-own-postgresql), one of them differs.

Run them in the directory with `.env` and `docker-compose.yml`. They stop the
app, so that the database and the photos match, and start it again at the end:

```bash
umask 077
mkdir -p backup
docker compose stop app
docker compose exec -T db pg_dump -U familyinator -Fc familyinator > backup/database.dump
docker compose run --rm -T app tar -cf - -C /app/family-files . > backup/family-files.tar
docker compose run --rm -T app tar -cf - -C /app/data-secrets . > backup/data-secrets.tar
cp .env docker-compose*.yml backup/
docker compose start app
```

Check that no command printed an error and that no file is empty:

```bash
ls -la backup
```

Then move the `backup` directory to another machine. It contains passwords and
keys, so keep it where only you can read it. The next backup overwrites the
files of the last one if they are still there. After you replace a key in
`keyring.json`, make a new backup: the old copy cannot read values encrypted
since.

## How to restore

You need the four parts of one backup and Docker on the server. Do not use an
older version of the app than the one that made the backup.

**1. Prepare the directory.**

- **A new server:** make a directory, copy `backup` into it, and take the
  settings and the Compose files from there:

  ```bash
  cp backup/.env backup/docker-compose*.yml .
  ```

- **A server where `install.sh` has already set up the app,** or the server the
  backup came from: copy `backup` next to the existing `.env` and keep that
  `.env`, because the database there was created with its password. Add the
  settings you had added yourself, such as single sign-on, from `backup/.env`.

::: warning This replaces the archive on this server
The next step deletes the database that is there now. If it holds anything you
need, back it up first, into a directory with another name.
:::

**2. Restore the database.** The first two commands also work when the app has
never run here:

```bash
docker compose stop app
docker compose up -d --wait db
docker compose exec -T db dropdb -U familyinator --if-exists --force familyinator
docker compose exec -T db createdb -U familyinator -T template0 familyinator
docker compose exec -T db pg_restore -U familyinator -d familyinator --exit-on-error < backup/database.dump
```

**3. Restore the photos and the keys:**

```bash
docker compose run --rm -T --cap-add FOWNER --entrypoint tar app -xf - -C /app/family-files < backup/family-files.tar
docker compose run --rm -T app tar -xf - -C /app/data-secrets < backup/data-secrets.tar
```

Without `data-secrets.tar`, leave out the second command and follow
[If `keyring.json` is lost](#if-keyring-json-is-lost) before you start the app.

**4. Start the app.** If its address or port is different on this server, change
`BROWSER_SESSION_PUBLIC_ORIGIN` and `APP_PORT` in `.env` first.

```bash
docker compose up -d --wait
```

It migrates an older database to the current version. Then sign in with an
account from the backup and open a few people with photos.

## With your own PostgreSQL

Everything above applies except the commands that name `db`. Use `pg_dump` and
`pg_restore` of your server's PostgreSQL version or a newer one, with the host,
user and database name from `DATABASE_URL`.

To back up, in place of `docker compose exec … pg_dump`:

```bash
pg_dump -h db.example.lan -U familyinator -Fc familyinator > backup/database.dump
```

To restore, stop the app, then create the database again as a superuser, for
example with `psql`. If the role does not exist on this server, create it first
([Requirements](./requirements#the-database)).

```sql
DROP DATABASE IF EXISTS familyinator WITH (FORCE);
CREATE DATABASE familyinator OWNER familyinator
  TEMPLATE template0 ENCODING 'UTF8' LOCALE 'en_US.utf8';
```

Load the backup and continue with step 3:

```bash
pg_restore -h db.example.lan -U familyinator -d familyinator --no-owner --exit-on-error < backup/database.dump
```

If the database has another address or password now, change `DATABASE_URL` in
`.env`.

## If `keyring.json` is lost

First look for a copy: with the original file back in the `data-secrets`
volume, nothing is lost. Without one, the ntfy access tokens cannot be read by
anyone, and the app needs a new keyring. Stop the app and run:

```bash
docker compose stop app
docker compose run --rm app /app/backend/.venv/bin/python -m scripts.secret_storage secrets-reset
```

The command lists what it would erase and how many values that is, and does
nothing until you type the phrase it shows. It then erases the ntfy access
tokens **for good** and creates a new keyring. People, families, events,
sources, photos, accounts, passwords and all other settings stay. If the
present keyring still opens the tokens, the command says so and stops.

Then start the app with `docker compose up -d`, back up the `data-secrets`
volume, and ask each person who uses an ntfy access token to enter it again
under Settings → Notifications.

## Changes made outside the app

Each database is served by one app process (the Compose file runs one). The
People page and the Dashboard cache archive summaries in that process and
refresh them when the app itself writes a change. After you change the
database manually or restore a backup, restart the app.
