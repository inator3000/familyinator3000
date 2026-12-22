# Workspaces and members

An archive (called a workspace in Settings) is one family history with its
own people, places, sources, photos and members. You can belong to several
archives and switch between them.

## Switch archives

The account menu at the bottom of the sidebar lists your archives, each with
its picture. When you select one, the current page shows the data of the
selected archive. **Manage workspaces** opens Settings.

Every account has a **personal archive**, which always belongs to you and
cannot be deleted. To create another archive, use the switcher next to the
Workspace heading in Settings and select **Create and switch**. A new archive
starts empty, with the default name forms.

## Members and roles

<ExampleSwitch />

<Shot name="desktop-members" alt="Settings → Members" />

| Role | Permissions |
| --- | --- |
| **Owner** | Everything, including managing members and deleting the archive |
| **Editor** | Add and change people, places, sources and photos, and the archive's settings |
| **Viewer** | Read-only access |

**Settings → Members** lists everyone in the archive. Owners can change roles
and remove members; the server determines which actions are available for
each row. An archive must always have at least one owner.

## When two people edit the same record

If someone saves a record while you have its form open, your save is refused
and nothing is overwritten. The form says who changed the record and when, and
what you typed stays in it.

**Load the newer version** puts the saved version into the form and lists what
you had typed above it. Choose **Put back** for each change you still want, or
**Copy** it to add it by hand, then save again. The same happens when the
earlier save was your own, from another tab or device.

## Inviting members

Owners can use **Settings → Member invites**:

1. Choose the role, **Editor** or **Viewer**, and how long the link is valid,
   from 1 to 30 days.
2. Copy the link. It is only shown once.
3. Send it. When a signed-in user opens `/join/<code>`, they are asked to
   join the archive.

You can revoke a link from the list before it is used.

An account and access to an archive are separate. A person without an
account can open the same link: it leads to sign-in and from there to
**Create account**, and the invitation opens right after they create one.
Unless registration is open, the account needs a code of its own, an
[invite code](../administration/accounts#invite-codes) from the instance's
admin. The link's code does not create an account.

## Archive settings

| Page | Contents |
| --- | --- |
| **General** | The archive's picture and name, a summary of its contents ("214 people · 3 families · …"), and options to leave or delete it |
| **Archive** | [Names](./people-and-names#patronymics), [name forms](./people-and-names#suggestions-from-name-forms), [research suggestions](./research#turn-checks-off), [upcoming dates](./timeline#upcoming-settings), [GEDCOM export](./export) |

<Shot name="desktop-settings-archive" alt="Settings → Archive" />

Owners can rename the archive; owners and editors can change its picture.

## Leave or delete an archive

- **Leave** on the General page removes you from the archive, and you no
  longer receive its notifications. If you are the only owner, you must make
  another member an owner first.
- **Delete workspace** (owners only) asks you to type the archive's name. It
  deletes the people, families, places, sources and files on disk for all
  members. You cannot delete an archive while an import is running.
