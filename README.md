<p align="center">
  <img src="docs/public/logo.svg" width="120" alt="">
</p>

<h1 align="center">Familyinator 3000</h1>

<p align="center">
  A self-hosted family history app: the people in a family, how they are
  related, and the events, places, sources and photos that tell their story.
</p>

<p align="center">
  <a href="https://family.inator3000.app">Docs</a> ·
  <a href="https://demo.family.inator3000.app">Demo</a> ·
  <a href="https://family.inator3000.app/install/docker-compose">Install</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

![The tree of Lesia Ukrainka's family](docs/public/screenshots/desktop-tree.webp)

<p align="center">
  <img src="docs/public/screenshots/phone-person.webp" width="200" alt="A person's page on a phone">
  <img src="docs/public/screenshots/phone-dashboard.webp" width="200" alt="The dashboard on a phone">
</p>

## Try it

The [demo](https://demo.family.inator3000.app) holds Lesia Ukrainka's family
and the Roosevelts, from Wikidata. Sign in as `demo`, password
`familyinator3000`; it is reset every hour.

## Quick start

You need Docker with Compose v2 and a PostgreSQL 16+ database with a UTF-8
locale.

```bash
mkdir familyinator && cd familyinator
curl -LO https://raw.githubusercontent.com/inator3000/familyinator3000/1.0.0/docker-compose.yml
curl -L -o .env https://raw.githubusercontent.com/inator3000/familyinator3000/1.0.0/.env.example
# set APP_IMAGE, DATABASE_URL, JWT_SECRET, BOOTSTRAP_CODE and BROWSER_SESSION_PUBLIC_ORIGIN in .env
docker compose up -d
```

Then follow [Install with Docker Compose](https://family.inator3000.app/install/docker-compose)
for the first account and the reverse proxy. Everything else is in the
[documentation](https://family.inator3000.app); its source is
[docs/](docs/README.md).

## License

[AGPL-3.0](LICENSE). Third-party parts are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Credits

Built on [FastAPI](https://fastapi.tiangolo.com), [Vue](https://vuejs.org)
and [PostgreSQL](https://www.postgresql.org); docs with
[VitePress](https://vitepress.dev). The demo's data comes from
[Wikidata](https://www.wikidata.org) (CC0) and its portraits from
[Wikimedia Commons](https://commons.wikimedia.org) (public domain and CC0
only), fetched on the demo's host. Maps by
[OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
