# Workspaces and members

An archive (a workspace, in Settings) is one family history with its own
people, places, sources, photos and members. You can be in several, and
switch between them.

## Switch archives

The account block at the foot of the sidebar lists your archives, each with
its picture. Pick one, and the page you are on reads the new archive's data.
**Manage workspaces** opens Settings.

Every account has a **personal archive**: it is always yours and cannot be
deleted. To start another, use the Workspace heading's switcher in Settings:
**Create and switch**. A new archive starts empty, with the default name
forms.

## Members and roles

![Settings → Members](/screenshots/desktop-members.webp){.shot}

| Role | May |
| --- | --- |
| **Owner** | Everything, members and deletion too |
| **Editor** | Add and change people, places, sources and photos, and the archive's settings |
| **Viewer** | Only look |

**Settings → Members** lists everyone in the archive. Owners change roles and
remove members; the server says what each row may do. An archive always keeps
at least one owner.

## Inviting members

Owners have **Settings → Member invites**:

1. Choose the role, **Editor** or **Viewer**, and how long the link lasts,
   1 to 30 days.
2. Copy the link. It is shown once.
3. Send it. Opened by someone signed in, `/join/<code>` asks them to join.

Revoke a link from the list before it is used. Someone without an account
needs an [invite code](../administration/accounts#invite-codes) first, or
open registration.

## The archive's own settings

| Page | What |
| --- | --- |
| **General** | The archive's picture and name, what it holds ("214 people · 3 families · …"), leaving it, deleting it |
| **Archive** | [Names](./people-and-names#patronymics), [name forms](./people-and-names#suggestions-from-name-forms), [research suggestions](./research#turn-checks-off), [upcoming dates](./timeline#upcoming-settings), [GEDCOM export](./export) |

![Settings → Archive](/screenshots/desktop-settings-archive.webp){.shot}

Owners rename the archive; owners and editors change its picture.

## Leave or delete an archive

- **Leave** on General takes you out. Its notifications to you stop. The only
  owner must make another member an owner first.
- **Delete workspace** (owners only) asks you to type its name. People,
  families, places, sources and the files on disk go, for every member. It is
  refused while an import runs.
