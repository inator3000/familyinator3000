# FAQ

## Is my family's data public?

No. Every page and every file requires an account, and only an archive's
members can see it. Your data stays on your server unless you export it, with
two exceptions: ntfy and Web Push notifications (if you turn them on) contain
the archive name and people's names, and members' browsers load map tiles
from the tile server ([Configuration](./configuration#the-map)).

## Can several people work on one archive?

Yes. Invite them as members, as editors or viewers
([Workspaces and members](../guides/workspaces)). Each member has their own
tree view, close family list and notification settings.

## Does it work on a phone?

Yes: every page works on a phone, with a tab bar at the bottom. Add the app
to the Home Screen to use it like a native app, and to receive Web Push on
an iPhone.

## Which languages are supported?

The app interface is in English. Names, places and notes can be in any
script, and search works across scripts. Relationship names on the tree are
available in English or Ukrainian. Name forms start with Ukrainian rules,
which you can change.

## Can I import my tree from another program?

Yes, as GEDCOM 5.5.1 or 7.0, with photos in a ZIP
([Import](../guides/import-gedcom)). Files from Family Tree Builder and Gramps
are tested.

## Can I export my data?

Yes, as GEDCOM with or without photos, at any time
([Export](../guides/export)).

## Does it make backups?

No. Back up the database, the photo directory, the `data-secrets` volume and
`.env` together; [Backup and restore](../install/backup-and-restore) has the
commands. A GEDCOM export is a copy of the data, not a backup.

## Does it find records for me?

No. It stores what you have found and suggests what to look for next
([Research suggestions](../guides/research)).

## Why is someone shown as living?

If no death is recorded, the status is determined from dates; see
[Living or deceased](../guides/people-and-names#living-or-deceased). Set
**Living** to Deceased on their page to override it.

## Why is a date not accepted?

Dates with slashes, such as `12/05/1921`, and two-digit years are ambiguous;
enter `12.05.1921` or `12 May 1921` instead
([Dates](../guides/events-and-dates#dates)).

## Where are the photos stored?

In a plain directory next to the Compose file, `./family-files`
([Photos and storage](../install/storage)).

## What does it cost, and what is the licence?

It is free of charge and is free software under the
[AGPL-3.0](https://github.com/inator3000/familyinator3000/blob/main/LICENSE).
If you run a modified version for other users, you must offer them its
source code.
