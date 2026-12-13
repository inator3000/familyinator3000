# Troubleshooting

## "This page is open at …, but the app's address is …"

The sign-in page says, for example:

> This page is open at `http://127.0.0.1:9100`, but the app’s address is
> `http://localhost:9100`.

and offers **Open `http://localhost:9100`**. The app only accepts sign-ins from
pages opened at its own address, `BROWSER_SESSION_PUBLIC_ORIGIN` in `.env`
(the **Address** question of the [setup script](./quick-start)). A browser
sends the page's address with every sign-in, and a session from any other
address is refused. That refusal is what an API client sees as
`403 Origin not allowed`, with the code `origin_not_allowed`.

An address is the scheme, the host and the port, all three. These are all
different addresses:

- `http://localhost:9100` and `http://127.0.0.1:9100`;
- `http://192.168.1.20:9100` and `http://family.local:9100`, even when both
  reach the same machine;
- `http://family.example.com` and `https://family.example.com`;
- `https://family.example.com` and `https://family.example.com:8443`.

**If you only use the app**, press **Open …**: it opens the same page at the
app's address, and you sign in there.

**If you run the app**, the server log names both addresses once for each one
it refuses:

```bash
docker compose logs app | grep "refused browser origin"
```

```text
refused browser origin 'http://127.0.0.1:9100'; the app's address is 'http://localhost:9100' (BROWSER_SESSION_PUBLIC_ORIGIN; list other addresses in BROWSER_SESSION_ALLOWED_ORIGINS)
```

Then do one of the following.

### Make this the app's address

Set the new address in `.env` and apply it:

```dotenv
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.1.20:9100
```

```bash
docker compose up -d
```

`docker compose up -d` recreates the app with the new `.env`. You can also run
the setup script again in the same directory and change **Address**: it keeps
your secrets and data ([Running it again](./quick-start#running-it-again)).

The address is also the one notifications link to and the base of the single
sign-on redirect URI. When you change it, change the redirect URI at your
identity provider as well ([Sign-in and single sign-on](./sign-in)). Everyone
signs in again at the new address.

### Keep this address as well

`BROWSER_SESSION_PUBLIC_ORIGIN` takes one address. List the others,
comma-separated, in `BROWSER_SESSION_ALLOWED_ORIGINS`:

```dotenv
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.31.101:9100
BROWSER_SESSION_ALLOWED_ORIGINS=http://10.12.255.5:9100,http://family.local:9100
BROWSER_SESSION_ALLOW_INSECURE=1
```

```bash
docker compose up -d
```

The setup script asks for these as **Other addresses**. Each of them:

- keeps its own sign-in, because browsers keep cookies per address: signing
  in at one address does not sign you in at another;
- is accepted for sign-in with a password. Notification links and single
  sign-on still use `BROWSER_SESSION_PUBLIC_ORIGIN`;
- follows the same rules as the main address. With an `https://` main address
  they must be `https://` as well. `http://` addresses need
  `BROWSER_SESSION_ALLOW_INSECURE=1` and a localhost or local network host.

Putting two addresses in `BROWSER_SESSION_PUBLIC_ORIGIN` stops the app with
"BROWSER_SESSION_PUBLIC_ORIGIN takes one address; put the others in
BROWSER_SESSION_ALLOWED_ORIGINS".

### Behind a reverse proxy

The address is the one people type, not the one the proxy forwards to. With
a proxy at `https://family.example.com` in front of `127.0.0.1:9100`, set
`BROWSER_SESSION_PUBLIC_ORIGIN=https://family.example.com` and open that
address, not the app's port. See [Reverse proxy](./reverse-proxy).
