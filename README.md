<p align="center">
  <img src="docs/public/logo.svg" width="120" alt="">
</p>

<h1 align="center">Familyinator 3000</h1>

<p align="center">
  A self-hosted family history app for recording people and their
  relationships, with events, places, sources and photos.
</p>

<p align="center">
  <a href="https://family.inator3000.app">Docs</a> ·
  <a href="https://demo.family.inator3000.app">Demo</a> ·
  <a href="https://family.inator3000.app/install/docker-compose">Install</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="https://github.com/inator3000/familyinator3000/releases">Releases</a>
</p>

![The tree of Eleanor Roosevelt's family](docs/public/screenshots/roosevelt/desktop-tree.webp)

<p align="center">
  <img src="docs/public/screenshots/roosevelt/phone-person.webp" width="200" alt="Eleanor Roosevelt's page on a phone">
  <img src="docs/public/screenshots/kosach/phone-person.webp" width="200" alt="Lesia Ukrainka's page on a phone, in Ukrainian">
</p>

## Try it

The [demo](https://demo.family.inator3000.app) contains the Roosevelts and
Lesia Ukrainka's family, with data from Wikidata. Sign in as `demo`,
password `familyinator3000`; the data is reset every hour.

## Quick start

You need Docker with Compose v2. In an empty directory, download the setup
script and run it:

```bash
mkdir familyinator && cd familyinator
curl -fsSLO https://raw.githubusercontent.com/inator3000/familyinator3000/v1.0.0/install.sh
sh install.sh
```

You can [read the script on GitHub](https://github.com/inator3000/familyinator3000/blob/v1.0.0/install.sh)
before you run it.

The script asks for the address, the port, the photo directory and the
database (PostgreSQL alongside the app, or your own server), writes `.env`
and `docker-compose.yml`, starts the app and creates the first account with
the app's [account command](https://family.inator3000.app/administration/accounts#from-the-command-line)
(the same command can also reset a forgotten password). See
[Quick start](https://family.inator3000.app/install/quick-start). To set up the app
manually instead, follow
[Install with Docker Compose](https://family.inator3000.app/install/docker-compose).
For everything else, see the [documentation](https://family.inator3000.app);
its source is in [docs/](docs/README.md).

## Contributing

Bug reports and pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
Report a security problem privately: [SECURITY.md](SECURITY.md).

## License

[AGPL-3.0](LICENSE). Third-party components are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Credits

Built on [FastAPI](https://fastapi.tiangolo.com), [Vue](https://vuejs.org)
and [PostgreSQL](https://www.postgresql.org); docs with
[VitePress](https://vitepress.dev). The demo data comes from
[Wikidata](https://www.wikidata.org) (CC0) and its portraits from
[Wikimedia Commons](https://commons.wikimedia.org) (public domain and CC0
only), downloaded on the demo server. Maps by
[OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
