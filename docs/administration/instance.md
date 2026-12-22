# Instance settings

Instance admins have access to **Settings → Instance**, which has two pages:
**Users** and **Registration**. The first account is an admin; admins can
make other accounts admins.

## Users

<ExampleSwitch />

<Shot name="desktop-users" alt="Settings → Instance → Users" />

| Action | Effect |
| --- | --- |
| **Make admin / Remove admin** | Grants or removes access to Settings → Instance |
| **Disable** | Signs the account out everywhere and revokes its API tokens. It can no longer sign in |
| **Enable** | Allows a disabled account to sign in again. Its old tokens remain revoked |
| **Reset password** | Creates a one-time link to `/reset-password` (**Copy reset link**) for a user who has forgotten their password. You need to send it to them yourself. **Also revoke all API tokens** in the same dialog also deletes the account's API tokens once the link is used; without it they keep working |

Accounts are never deleted, so that an archive keeps a record of who made
each change. Disable an account instead.

## Registration

<Shot name="desktop-registration" alt="Settings → Instance → Registration" />

| Setting | Choices |
| --- | --- |
| **Registration** | Open (anyone can register), Invite only, or Closed |
| **Who may create invites** | Everyone, or Admins only. The default for a new installation is Admins only |
| **Single sign-on** | Read-only: whether it is configured, the redirect URI to register with the provider, and **Test**, which checks whether the provider responds. It is configured in the server's environment ([Sign-in and single sign-on](../install/sign-in)) |

::: details Installations upgraded from a version without admins
If there is no admin, migration `0026_instance_admin` makes the oldest account
the admin, and allows all accounts to continue creating invites, as before.
An installation that already has an admin keeps its roles. Invite codes
created before the upgrade remain valid.
:::
