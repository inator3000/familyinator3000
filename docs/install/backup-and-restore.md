# Backup and restore

Familyinator does not create, schedule, store or restore backups. Include its
data in your host's backups. This page lists what to back up and how to
restore it.

## What to back up

| Item | Location | Contents |
| --- | --- | --- |
| **The database** | Your PostgreSQL | People, families, events, places, sources, citations, accounts, settings, name forms, photo titles and crops |
| **The photo directory** | `FAMILY_FILES_HOST_DIR`, by default `./family-files` | The originals of all photos and scans, their WebP copies and the portraits. This is the only copy of the originals |
| **The `data-secrets` volume** | Docker volume, `/app/data-secrets` in the container | Two files that are created once and never replaced (see below) |

The database and the photo directory must be **restored together**: a
database newer than the files refers to photos that do not exist, and files
newer than the database are never shown.

The `data-secrets` volume contains:

| File | Created by | If it is lost |
| --- | --- | --- |
| `keyring.json` | The first migration | The ntfy access tokens in the database cannot be decrypted. The app refuses to start rather than create a new keyring. Restore the keyring that encrypted them, or [erase the tokens](#if-keyring-json-is-lost) |
| `web-push-vapid.key` | The first start | The app creates a new key, and each device that had notifications enabled asks for permission again on its next visit |

Back up the volume separately from the database, and again after each key
rotation.

## How to back up

1. Choose a time when the app is not in use: stop the app, or at least make
   sure that no upload or import is running.
2. Dump the database (`pg_dump`) and copy the photo directory at the same
   time. Store the two copies together and label them as a pair.
3. Copy the `data-secrets` volume.
4. Store the copies on another host.

::: tip A GEDCOM export is not a backup
An export (Settings → Archive) is a copy for use in other programs.
Importing it again restores the people, families, events, sources and
photos, but not the accounts, members, invites, tree and other settings,
name forms or the place hierarchy: places are restored as the place names
recorded on each event.
:::

## How to restore

1. Stop the app.
2. Restore the database into PostgreSQL and the directory into
   `FAMILY_FILES_HOST_DIR`, **from the same pair**.
3. Restore `data-secrets` if it was lost.
4. Start the app. It migrates an older database to the current version.
5. Check `/api/ready`, sign in and open a few people with photos.

::: warning
Never run an older image against a database that a newer image has already
migrated. Restore the matching backup instead.
:::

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
