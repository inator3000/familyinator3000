# Accounts and invites

An account belongs to one person. It can be a member of several archives
([Workspaces and members](../guides/workspaces)). This page covers the
accounts themselves: how they are created and which settings each user can
change.

## Creating accounts

| Method | How |
| --- | --- |
| **The first account** | Registered with `BOOTSTRAP_CODE`; it becomes the instance admin ([Install](../install/docker-compose#_4-create-the-first-account)), or created [from the command line](#from-the-command-line) |
| **An invite code** | An existing user creates a code in **Settings → Invites** and gives it to the new user, who enters it on the Register page |
| **Open registration** | The admin enables it in [Instance settings](./instance); the Register page then does not ask for a code |
| **Single sign-on** | With `OIDC_AUTO_REGISTER=on`, the account is created on the first sign-in through the provider ([Sign-in](../install/sign-in)) |
| **The command line** | The server administrator creates it in the app container ([below](#from-the-command-line)) |

Each new account starts with its own empty archive. To give someone access
to **your** archive, invite them as a member instead of, or in addition to,
creating an account:
[Member invites](../guides/workspaces#inviting-members).

## Invite codes

**Settings → Invites** creates a code like `FAMILY-XXXX-XXXX-XXXX`.

- It is shown **only once**, when it is created. Copy it at that point.
- It can be used for `INVITE_TTL_DAYS` days (7 by default), and the dialog
  shows when it expires.
- The list shows each code as `FAMILY-••••-••••-XXXX`: only the last four
  characters are stored, together with a SHA-256 hash of the whole code.
- Revoke a code from the list before it is used.

An instance setting controls who can create invites: everyone, or admins only
([Instance settings](./instance#registration)).

## Account settings

Each user can change these settings for their own account:

| Settings page | Contents |
| --- | --- |
| **Account** | The password, a profile picture (the server crops and re-encodes it) and the linked single sign-on identity |
| **Preferences** | Date format, clock, first day of the week and time zone. The time zone determines the current date for birthdays and ages |
| **Notifications** | Devices, close family and notification times ([Close family](../guides/close-family)) |
| **API tokens** | Tokens for scripts ([API tokens](./api-tokens)) |
| **Sessions** | Where the account is signed in, with the browser, IP address and sign-in method. You can sign out one session or all other sessions |

An account that signs in only through single sign-on has no password.

## Forgotten passwords

There is no password reset by email. An admin creates a one-time password
reset link in **Settings → Instance → Users** and gives it to the user; the
link opens `/reset-password`. The server administrator can also set a new
password [from the command line](#from-the-command-line), which also works if
the admin has lost their own password.

## From the command line

The server administrator can create accounts and set passwords in the app
container, from the directory that contains `docker-compose.yml`. Use the
app's own Python interpreter, because `docker compose exec` bypasses the
image's entrypoint:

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

- **create** applies the same username and password rules as the
  **Register** page, and creates an empty archive for the account. It does
  not require an invite, regardless of the registration mode. If the
  installation has no accounts yet, the new account becomes the instance
  admin, and the setup code (`BOOTSTRAP_CODE`) no longer works afterwards.
  The command fails when password sign-in is disabled
  ([Sign-in](../install/sign-in)).
- **set-password** has the same effect as a password reset link: the
  account is signed out everywhere, its devices stop receiving notifications
  until the user signs in again, and any unused reset link stops working.

The password is entered twice and is not displayed. It cannot be passed as a
command-line option, because it would then appear in the process list and
the shell history. In a script, pipe it in with `-T` and `--password-stdin`
instead:

```sh
printf '%s\n' "$password" | docker compose exec -T app /app/backend/.venv/bin/python \
  -m inator_backend_kit.accounts app.main:auth create --username anna --password-stdin
```

No secrets are printed. Exit status 3 means the username is already taken,
4 means the account does not exist, 5 means the username or password does
not meet the rules (or the two entries do not match), and 6 means the
database cannot be reached.

On the [public demo](./public-demo), accounts cannot be changed through the
web interface. This command still works, because it runs on the server.

## Removing someone

Familyinator does not delete accounts, so that an archive keeps a record of
who made each change. Instead, an admin **disables** the account
([Users](./instance#users)). To remove someone from a single archive, remove
them as a member
([Members](../guides/workspaces#members-and-roles)).
