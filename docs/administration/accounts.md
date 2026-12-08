# Accounts and invites

An account is one person signing in. It can be a member of several
archives ([Workspaces and members](../guides/workspaces)). This page is about
the accounts themselves: how people get one, and what each can change.

## How people get an account

| Way | How |
| --- | --- |
| **The first account** | Registers with `BOOTSTRAP_CODE` and is the instance admin ([Install](../install/docker-compose#_4-create-the-first-account)), or is created [from the command line](#from-the-command-line) |
| **An invite code** | Someone makes one in **Settings → Invites** and hands it over; the new person enters it on the Register page |
| **Open registration** | The admin opens it in [Instance settings](./instance); the Register page then asks for no code |
| **Single sign-on** | With `OIDC_AUTO_REGISTER=on`, the first sign-in through the provider makes the account ([Sign-in](../install/sign-in)) |
| **The command line** | Whoever runs the server creates it in the app container ([below](#from-the-command-line)) |

Every new account starts with an empty archive of its own. To bring someone
into **your** archive, invite them as a member instead, or as well:
[Member invites](../guides/workspaces#inviting-members).

## Invite codes

**Settings → Invites** makes a code like `FAMILY-XXXX-XXXX-XXXX`.

- It is shown **once**, as it is made. Copy it then.
- It stays redeemable for `INVITE_TTL_DAYS` days (7 by default), and the
  dialog says when it expires.
- The list shows each code as `FAMILY-••••-••••-XXXX`: only its last four
  characters are kept, beside a SHA-256 of the whole code.
- Revoke a code from the list before it is used.

Who may make invites is an instance setting: everyone, or admins only
([Instance settings](./instance#registration)).

## What each account changes itself

| Settings page | What is there |
| --- | --- |
| **Account** | The password, a picture (the server crops and re-encodes it) and the single sign-on identity the account is linked to |
| **Preferences** | Date format, clock, first day of the week and time zone. The time zone is the app's "today" for birthdays and ages |
| **Notifications** | Devices, close family and when notices come ([Close family](../guides/close-family)) |
| **API tokens** | Tokens for scripts ([API tokens](./api-tokens)) |
| **Sessions** | Where the account is signed in, with browser, address and how it signed in. Sign out one, or all others |

An account that signs in only through single sign-on has no password.

## Forgotten passwords

There is no e-mail reset. An admin makes a one-time password-reset link in
**Settings → Instance → Users** and hands it over; it opens
`/reset-password`. Whoever runs the server can also set a new password
[from the command line](#from-the-command-line), which also works when the
admin's own password is lost.

## From the command line

Whoever runs the server can create accounts and set passwords in the app
container, from the directory with `docker-compose.yml`. Use the interpreter
that runs the app, because `docker compose exec` skips the image's entrypoint:

```sh
# Create an account; --admin makes it an instance admin
docker compose exec app /app/backend/.venv/bin/python -m inator_backend_kit.accounts \
  app.main:auth create --username anna [--admin]

# Give an account a new password
docker compose exec app /app/backend/.venv/bin/python -m inator_backend_kit.accounts \
  app.main:auth set-password --username anna

# List the accounts: username, admin or -, created (UTC)
docker compose exec app /app/backend/.venv/bin/python -m inator_backend_kit.accounts \
  app.main:auth list
```

- **create** follows the **Register** page's rules for the username and the
  password, and gives the account its own empty archive. It needs no invite,
  whatever the registration mode. On an install with no account yet, the
  account is the instance admin and the setup code (`BOOTSTRAP_CODE`) opens
  nothing afterwards. It is refused when password sign-in is switched off
  ([Sign-in](../install/sign-in)).
- **set-password** does what a password-reset link does: the account is
  signed out everywhere, its devices get no more notifications until it
  signs in again, and a reset link not yet used stops working.

The password is asked twice and not shown. It is never an option on the
command line, where the process list and the shell history would keep it.
A script pipes it in with `-T` and `--password-stdin` instead:

```sh
printf '%s\n' "$password" | docker compose exec -T app /app/backend/.venv/bin/python \
  -m inator_backend_kit.accounts app.main:auth create --username anna --password-stdin
```

Nothing secret is printed. Exit status 3 means the username is taken, 4 no
such account, 5 a username or password the rules refuse (or the two entries
differ), and 6 the database cannot be reached.

On the [public demo](./public-demo), the web pages cannot change accounts.
This command still can, because it runs on the server.

## Removing someone

Familyinator deletes no accounts: an archive keeps who wrote what. An admin
**disables** the account instead ([Users](./instance#users)). To take someone
out of one archive only, remove them as a member
([Members](../guides/workspaces#members-and-roles)).
