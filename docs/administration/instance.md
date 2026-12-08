# Instance settings

Instance admins have **Settings → Instance**, with two pages: **Users** and
**Registration**. The first account is an admin; an admin can make others.

## Users

![Settings → Instance → Users](/screenshots/desktop-users.webp){.shot}

| Action | What it does |
| --- | --- |
| **Make admin / Remove admin** | Gives or takes Settings → Instance |
| **Disable** | Signs the account out everywhere and revokes its API tokens. It can no longer sign in |
| **Enable** | Lets a disabled account sign in again. Its old tokens stay revoked |
| **Reset password** | Makes a one-time link to `/reset-password` (**Copy reset link**), for someone who forgot their password. Hand it over yourself |

No account is ever deleted: an archive keeps who wrote what. Disable one
instead.

## Registration

![Settings → Instance → Registration](/screenshots/desktop-registration.webp){.shot}

| Setting | Choices |
| --- | --- |
| **Registration** | Open (anyone may register), Invite only, or Closed |
| **Who may create invites** | Everyone, or Admins only. A new install starts with admins only |
| **Single sign-on** | Read only: whether it is set up, the redirect URI to register at the provider, and **Test**, which asks the provider whether it answers. It is configured in the server's environment ([Sign-in and single sign-on](../install/sign-in)) |

::: details An install upgraded from before admins existed
Migration `0026_instance_admin` makes the oldest account the admin when there
is none, and lets every account keep making invites, as before. An install
that already has an admin keeps its roles. Invite codes handed out before
the upgrade keep working.
:::
