# Backup and restore

Familyinator does not make, schedule, keep or restore backups. They are your
job, done with the rest of the host. This page says what to back up and how
to put it back.

## What to back up

| What | Where | Why |
| --- | --- | --- |
| **The database** | Your PostgreSQL | People, families, events, places, sources, citations, accounts, settings, name forms, photo titles and crops |
| **The photo directory** | `FAMILY_FILES_HOST_DIR`, by default `./family-files` | The originals of every photo and scan, their WebP copies and the portraits. It is the only copy of the originals |
| **The `data-secrets` volume** | Docker volume, `/app/data-secrets` in the container | Two files made once and kept for good, below |

The database and the photo directory are **one recovery unit**: a database
newer than its files points at photos that are not there, and files newer
than the database are never shown.

The `data-secrets` volume holds:

| File | Made by | Without it |
| --- | --- | --- |
| `keyring.json` | The first migration | The ntfy access tokens in the database cannot be read back. The app refuses to start rather than make a new keyring; the way out is restoring the keyring that wrote them |
| `web-push-vapid.key` | The first start | The app makes a new key, and every device that had notifications on asks for them again on its next visit |

Back the volume up apart from the database, and again after a key rotation.

## How to back up

1. Pick a quiet moment: stop the app, or at least make sure no upload or
   import runs.
2. Dump the database (`pg_dump`) and copy the photo directory in the same
   window. Keep the two copies together as one named pair.
3. Copy the `data-secrets` volume.
4. Keep the copies off this host.

::: tip A GEDCOM export is not a backup
An export (Settings → Archive) is a spare copy for other programs. Importing
it again gives back the people, families, events, sources and photos, but not
the accounts, members, invites, tree and other settings, name forms or the
place structure: places come back as the names each event had.
:::

## How to restore

1. Stop the app.
2. Restore the database into PostgreSQL and the directory into
   `FAMILY_FILES_HOST_DIR`, **from the same pair**.
3. Restore `data-secrets` if it was lost.
4. Start the app. It migrates an older database to its own version.
5. Check `/api/ready`, sign in and open a few people with photos.

::: warning
Never point an older image at a database a newer one has migrated. Restore
the matching backup instead.
:::

## Changes made outside the app

One app process serves a database (the Compose file runs one). People and
the Dashboard keep the archive's summaries in that process and learn from its
own writes when the archive changed. After a change made in the database by
hand, or a restore, restart the app.
