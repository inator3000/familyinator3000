# Reverse proxy

The app speaks plain HTTP on port 9100 (`APP_PORT`). Anything beyond a LAN test needs a
reverse proxy with HTTPS in front of it: browser sessions use `Secure`
cookies by default, and Web Push only works over HTTPS.

## What the proxy must do

- **Serve the origin you named** in `BROWSER_SESSION_PUBLIC_ORIGIN`, exactly
  (scheme, host and port), and pass every path to the app: the web app and
  its API under `/api` are one site.
- **Append or replace `X-Forwarded-For`** with the client's address, and set
  `X-Forwarded-Proto`. The app trusts these headers only from the addresses
  in `FORWARDED_ALLOW_IPS`.
- **Accept large uploads.** A photo or scan may be up to 25 MiB
  (`FAMILY_FILE_MAX_BYTES`), a GEDCOM file or ZIP up to 1 GiB
  (`FAMILY_IMPORT_MAX_BYTES`).

## Trusting the proxy

Compose binds the app's port to `127.0.0.1` (`APP_BIND_ADDRESS`), so a proxy
on the same host reaches it at `127.0.0.1:9100`.

`FORWARDED_ALLOW_IPS` trusts loopback and the default Docker bridge range
(`127.0.0.1,172.16.0.0/12`). Narrow it to the exact address or CIDR of your
proxy.

::: warning
Never set `FORWARDED_ALLOW_IPS=*` on an app port others can reach: anyone
could then claim any client address. Set `APP_BIND_ADDRESS=0.0.0.0` only for
an intentional direct or LAN exposure, such as a proxy on another machine.
:::

## Caddy

```text
family.example.com {
    reverse_proxy 127.0.0.1:9100
}
```

Caddy gets the certificate, sets `X-Forwarded-For` and
`X-Forwarded-Proto`, and puts no limit on the request body.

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

Nginx Proxy Manager's default `client_max_body_size` is 2000m, enough for
the 1 GiB import limit.

## Without HTTPS on a LAN

A plain-HTTP install on a LAN must name its exact origin and acknowledge it:

```dotenv
APP_BIND_ADDRESS=0.0.0.0
BROWSER_SESSION_PUBLIC_ORIGIN=http://192.168.1.20:9100
BROWSER_SESSION_ALLOW_INSECURE=1
```

Public HTTP origins are refused at start; only local and LAN hosts are
accepted in this mode. `HttpOnly`, `SameSite=Strict`, rotation, replay
detection and server-side revocation stay on.

## How sign-in uses the origin

If you move the app to another address, change
`BROWSER_SESSION_PUBLIC_ORIGIN` with it: sign-in, single sign-on's redirect
URI and push notifications depend on it.

::: details Cookies and tokens
Browser sign-in keeps access tokens in memory and refresh sessions in
host-only `HttpOnly`, `SameSite=Strict` cookies, `Secure` by default.
:::
