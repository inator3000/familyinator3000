# Sign-in and single sign-on

Users sign in with a username and password, through an OpenID Connect
provider such as Authentik, or both.

## Password sign-in

Enabled by default. The first account is registered with `BOOTSTRAP_CODE`
and becomes the instance admin (see [Install](./docker-compose#_4-create-the-first-account)).
Everyone else registers with an invite, unless the admin opens or closes
registration in [Instance settings](../administration/instance).

A sign-in on a device lasts 30 days; its access token is renewed
automatically every 10 minutes. You can see and end your sessions in
**Settings → Sessions**.

## Single sign-on (OpenID Connect)

Disabled until `OIDC_ISSUER` and `OIDC_CLIENT_ID` are set. The sign-in page
then shows a "Sign in with …" button, and each user links their provider
identity in **Settings → Account**. Accounts are matched only by the
provider's subject identifier, never by email address.

### Set up the provider

1. Create an OAuth2/OpenID application with your provider.
2. Set its redirect URI to
   `<BROWSER_SESSION_PUBLIC_ORIGIN>/api/auth/oidc/sso/callback`.
   **Settings → Instance → Registration** shows the exact value.
3. Add the issuer, client ID and secret to `.env` and restart the app:

```dotenv
OIDC_ISSUER=https://auth.example.org/application/o/familyinator/
OIDC_CLIENT_ID=…
OIDC_CLIENT_SECRET=…
OIDC_BUTTON_LABEL=Authentik
```

4. Sign in with your password and link the provider in **Settings → Account**.

### Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `OIDC_ISSUER` | unset | The provider's issuer URL, `https://` only, exactly as given in its discovery document (for Authentik, including the trailing slash) |
| `OIDC_CLIENT_ID` | unset | The client ID from the provider |
| `OIDC_CLIENT_SECRET` | unset | The client secret. If unset, the app acts as a public client (PKCE only). Never stored or displayed |
| `OIDC_BUTTON_LABEL` | `SSO` | The provider name shown on the button, as in "Sign in with Authentik" |
| `OIDC_ENABLED` | `on` once configured | `off` hides the button but keeps the other values |
| `OIDC_AUTO_REGISTER` | `off` | `on` creates an account the first time someone signs in with an identity that is not linked to any account |
| `PASSWORD_LOGIN` | `on` | `off` disables password sign-in for everyone, but only after an admin has linked their own account |
| `PASSWORD_LOGIN_BREAK_GLASS` | `off` | For emergencies only; see below |
| `OIDC_LOGOUT_AT_PROVIDER` | `on` | Signing out of a single sign-on session also signs out at the provider; `off` signs out of Familyinator only |

If a value is invalid, the app does not start, and the log shows which
variable is wrong.

### Authentik

- **Signing out at the provider** (enabled by default): leave the provider's
  *Post logout redirect URIs* **empty** (if one is registered, Authentik asks
  for an ID token, which Familyinator does not store), and set the
  application's *Launch URL* to `https://<your origin>/login`; Authentik uses
  it for its "Log back into" button.
- **Ending sessions from Authentik** (optional; when a user signs out in
  Authentik or is deactivated): set the provider's *Logout URI* to
  `https://<your origin>/api/auth/oidc/sso/backchannel-logout` and *Logout
  Method* to **Back-channel** (Authentik 2025.8 or later). Authentik
  then ends all single sign-on sessions of that account in Familyinator.

### When the provider is down

With `PASSWORD_LOGIN=off`, nobody can sign in while the provider is
unavailable. `PASSWORD_LOGIN_BREAK_GLASS=on` (`1`, `true` and `yes` are also
accepted) allows admins to sign in with their password:

1. Set it and restart the app.
2. Sign in as an admin and make the changes you need.
3. Remove the setting and restart again.
