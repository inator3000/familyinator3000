# API

Everything the web app does goes through one HTTP API under `/api`. Scripts
use it with an [API token](../administration/api-tokens).

## Where the schema is

| | |
| --- | --- |
| **Swagger UI** | `/docs` on your install |
| **ReDoc** | `/redoc` on your install |
| **OpenAPI schema** | `/openapi.json`, always served. The same schema is in the repository as [`docs/openapi.json`](https://github.com/inator3000/familyinator3000/blob/main/docs/openapi.json), checked against the server in CI |

`ENABLE_API_DOCS=0` turns off `/docs` and `/redoc`, not `/openapi.json`.

## Signing requests

| Caller | How |
| --- | --- |
| A script | `X-API-Token: family_…`. The token belongs to one archive |
| The web app | A bearer access token from its browser session, and `X-Workspace-ID` naming the archive |

Account routes (password, notifications, sessions, the account's picture)
take a signed-in session, not a token.

## Conventions

| | |
| --- | --- |
| **Lists** | `limit` and `cursor`; the answer carries `items`, `next_cursor`, `has_more` and, where counted, `total` |
| **Errors** | A JSON `detail`. Errors the app explains carry a stable `code` in it, such as `import.in_progress` or `demo.disabled`, with `params` |
| **Archive scope** | Every route acts inside one archive. Another archive's ids answer like ids never issued |
| **Dates** | Genealogical dates are objects with a qualifier, a start, an optional end, a calendar and a phrase, plus their GEDCOM text |
| **Text** | A NUL or a lone surrogate answers 422 naming the field. Names, places, titles, pages, URLs and custom event types are one line; notes, the biography, descriptions and citation text keep their lines |
| **Today** | `X-Timezone` names the caller's time zone, so birthdays, ages and "today" follow its calendar |

## A few routes

| Route | What it does |
| --- | --- |
| `GET /api/tokens/whoami` | Which account and archive a token acts for |
| `GET /api/people?q=…` | People whose names match, in any case, accent and script |
| `GET /api/people/{id}` | One person with names, events, relatives, sources and suggestions |
| `GET /api/tree` | The tree around a focus, as the Tree page draws it |
| `GET /api/upcoming` | Birthdays and anniversaries ahead |
| `GET /api/search?q=…` | People, places and sources by name, and the app's pages |
| `GET /api/export/gedcom` | The archive as GEDCOM: `version=7.0` or `5.5.1`, `with_media`, `keep_locations` ([Export](../guides/export)) |
| `GET /api/imports/active` | Whether an import runs in the archive |
| `GET /api/demo` | Public: whether this is a demo, and its next reset |
| `GET /api/ready` | Public: 200 once the app is up, 503 while the disk is short |
| `GET /api/version` | The running version |
