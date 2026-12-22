# Reverse proxy

The app serves plain HTTP on port 9100 (`APP_PORT`). For anything other than
a test on your local network, put a reverse proxy with HTTPS in front of it:
browser sessions use `Secure` cookies by default, and Web Push only works over
HTTPS.

## Proxy requirements

- **Serve the origin set** in `BROWSER_SESSION_PUBLIC_ORIGIN` exactly
  (scheme, host and port), and forward all paths to the app: the web app and
  its API under `/api` are served from the same site.
- **Append or replace `X-Forwarded-For`** with the client's address, and set
  `X-Forwarded-Proto`. The app only trusts these headers from the addresses
  in `FORWARDED_ALLOW_IPS`.
- **Allow large uploads.** A photo or scan can be up to 25 MiB
  (`FAMILY_FILE_MAX_BYTES`), a GEDCOM file or ZIP up to 1 GiB
  (`FAMILY_IMPORT_MAX_BYTES`).

## Trusting the proxy

Compose binds the app's port to `127.0.0.1` (`APP_BIND_ADDRESS`), so a proxy
on the same host connects to it at `127.0.0.1:9100`.

By default, `FORWARDED_ALLOW_IPS` trusts loopback and the default Docker
bridge range (`127.0.0.1,172.16.0.0/12`). Restrict it to the exact address or
CIDR of your proxy.

Without a proxy, set `FORWARDED_ALLOW_IPS=127.0.0.1`: a local network can use
the same range as Docker. The setup script does this when people open the app
directly at an `http://` address on the network.

::: warning
Never set `FORWARDED_ALLOW_IPS=*` when other hosts can reach the app's port:
anyone could then send a forged client address. Set `APP_BIND_ADDRESS=0.0.0.0`
only if you intend to expose the port directly or on your local network, for
example for a proxy on another machine.
:::

## Caddy

```text
family.example.com {
    reverse_proxy 127.0.0.1:9100
}
```

Caddy obtains the certificate, sets `X-Forwarded-For` and
`X-Forwarded-Proto`, and does not limit the request body size.

## nginx

```nginx
server {
    listen 443 ssl;
    server_name family.example.com;
    # ssl_certificate and ssl_certificate_key as for your other sites

    client_max_body_size 1100m;   # GEDCOM ZIPs up to 1 GiB

    location / {
        proxy_pass http://127.0.0.1:9100;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

The default `client_max_body_size` in Nginx Proxy Manager is 2000m, which is
enough for the 1 GiB import limit.

## Without HTTPS on a local network

A plain HTTP installation on a local network must set its exact origin and
explicitly allow insecure sessions:

```dotenv
APP_BIND_ADDRESS=0.0.0.0
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.1.20:9100
BROWSER_SESSION_ALLOW_INSECURE=1
```

The app does not start with a public HTTP origin; in this mode only localhost
and local network addresses are accepted. `HttpOnly`, `SameSite=Strict`,
token rotation, replay detection and server-side revocation remain enabled.

## How sign-in uses the origin

If you move the app to another address, update
`BROWSER_SESSION_PUBLIC_ORIGIN` as well: sign-in, the single sign-on redirect
URI and push notifications depend on it. A page opened at any other address
cannot sign in, and says which address to open; to accept more than one, see
[Troubleshooting](./troubleshooting).

::: details Cookies and tokens
Browser sign-in keeps access tokens in memory and refresh sessions in
host-only `HttpOnly`, `SameSite=Strict` cookies, `Secure` by default.
:::
