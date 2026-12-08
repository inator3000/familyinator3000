# Sign-in and single sign-on

People sign in with a user name and password, through an OpenID Connect
provider such as Authentik, or both.

## Password sign-in

On by default. The first account registers with `BOOTSTRAP_CODE` and is the
instance admin (see [Install](./docker-compose#_4-create-the-first-account)).
Everyone else registers with an invite, unless the admin opens or closes
registration in [Instance settings](../administration/instance).

A sign-in lasts 30 days on a device; the access token behind it is renewed
every 10 minutes without asking. Each account sees and ends its sign-ins in
**Settings → Sessions**.

## Single sign-on (OpenID Connect)

Off until `OIDC_ISSUER` and `OIDC_CLIENT_ID` are set. Then the sign-in page
has a "Sign in with …" button, and each account links its provider identity
in **Settings → Account**. Accounts are matched by the provider's subject
only, never by e-mail.

### Set up the provider

1. Make an OAuth2/OpenID application at the provider.
2. Set its redirect URI to
   `<BROWSER_SESSION_PUBLIC_ORIGIN>/api/auth/oidc/sso/callback`.
   **Settings → Instance → Registration** shows the exact value.
3. Put the issuer, client ID and secret in `.env` and restart:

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
| `OIDC_ISSUER` | unset | The provider's issuer URL, `https://` only, exactly as its discovery document names it (Authentik: trailing slash included) |
| `OIDC_CLIENT_ID` | unset | The client ID at the provider |
| `OIDC_CLIENT_SECRET` | unset | The client secret. Unset makes a public client (PKCE only). Never stored or shown |
| `OIDC_BUTTON_LABEL` | `SSO` | The provider's name on the button: "Sign in with Authentik" |
| `OIDC_ENABLED` | `on` once configured | `off` hides the button and keeps the other values |
| `OIDC_AUTO_REGISTER` | `off` | `on` makes an account on the first sign-in of an identity nobody has linked |
| `PASSWORD_LOGIN` | `on` | `off` turns password sign-in off for everyone, but only once an admin has linked their own account |
| `PASSWORD_LOGIN_BREAK_GLASS` | `off` | Emergency only, see below |
| `OIDC_LOGOUT_AT_PROVIDER` | `on` | Signing out of a single sign-on session also signs out at the provider; `off` signs out of Familyinator only |

If a value cannot be used, the app does not start, and the log names the
variable.

### Authentik

- **Signing out there too** (on by default): leave the provider's *Post
  logout redirect URIs* **empty** (a registered one makes Authentik ask for
  an ID token Familyinator does not keep), and set the application's *Launch
  URL* to `https://<your origin>/login`, for its "Log back into" button.
- **Letting Authentik end sessions** (optional; sign-out at Authentik, a
  deactivated user): set the provider's *Logout URI* to
  `https://<your origin>/api/auth/oidc/sso/backchannel-logout` and *Logout
  Method* to **Back-channel** (Authentik 2025.8 or later). It ends every
  single sign-on session of that account in Familyinator.

### When the provider is down

With `PASSWORD_LOGIN=off`, nobody can sign in while the provider is down.
`PASSWORD_LOGIN_BREAK_GLASS=on` (`1`, `true` and `yes` count too) lets
admins sign in with their password:

1. Set it and restart.
2. Sign in as an admin and do what you need.
3. Remove it and restart again.
