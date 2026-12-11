# Familyinator 3000 documentation

This directory is the source of the documentation site,
[family.inator3000.app](https://family.inator3000.app), built with
[VitePress](https://vitepress.dev). The pages are plain Markdown and can also
be read here:

- [Overview](overview.md), [Demo](demo.md)
- Install: [requirements](install/requirements.md),
  [quick start with the setup script](install/quick-start.md),
  [Docker Compose](install/docker-compose.md),
  [reverse proxy](install/reverse-proxy.md),
  [sign-in and single sign-on](install/sign-in.md),
  [photos and storage](install/storage.md),
  [backup and restore](install/backup-and-restore.md),
  [upgrading](install/upgrading.md)
- Guides: [people and names](guides/people-and-names.md),
  [families](guides/families.md), [events and dates](guides/events-and-dates.md),
  [places and the map](guides/places.md), [sources](guides/sources.md),
  [photos](guides/photos.md), [the tree](guides/tree.md),
  [timeline](guides/timeline.md), [close family](guides/close-family.md),
  [research suggestions](guides/research.md),
  [workspaces and members](guides/workspaces.md),
  [import](guides/import-gedcom.md), [export](guides/export.md)
- Administration: [accounts and invites](administration/accounts.md),
  [instance settings](administration/instance.md),
  [API tokens](administration/api-tokens.md),
  [running a public demo](administration/public-demo.md)
- Reference: [configuration](reference/configuration.md),
  [API](reference/api.md), [GEDCOM extensions](reference/gedcom-extensions.md),
  [development](reference/development.md), [FAQ](reference/faq.md)

`openapi.json` is the API schema served by the backend (CI checks that the
two match).

## Building the site

```bash
cd docs
npm ci
npm run docs:dev           # a local preview with live reload
npm run docs:build         # static files in docs/.vitepress/dist
npm run docs:check-links   # checks all links between pages and their anchors
```

Screenshots are stored in `public/screenshots/` (WebP), one set per example
family (`roosevelt/`, the default, and `kosach/`). `screenshots/shoot.sh`
re-shoots both from the demo seed data; see reference/development.md.
