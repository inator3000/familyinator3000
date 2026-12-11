# API

The web app uses a single HTTP API under `/api` for everything it does.
Scripts can use the same API with an [API token](../administration/api-tokens).

## API schema

| | |
| --- | --- |
| **Swagger UI** | `/docs` on your install |
| **ReDoc** | `/redoc` on your install |
| **OpenAPI schema** | `/openapi.json`, always available. The same schema is in the repository as [`docs/openapi.json`](https://github.com/inator3000/familyinator3000/blob/main/docs/openapi.json); CI checks that it matches the server |

`ENABLE_API_DOCS=0` disables `/docs` and `/redoc`, but not `/openapi.json`.

## Authentication

| Caller | How |
| --- | --- |
| A script | `X-API-Token: family_…`. The token belongs to one archive |
| The web app | A bearer access token from its browser session, and `X-Workspace-ID` with the archive ID |

Account endpoints (password, notifications, sessions, profile picture)
require a signed-in session; API tokens are not accepted.

## Conventions

| | |
| --- | --- |
| **Lists** | `limit` and `cursor`; the response contains `items`, `next_cursor`, `has_more` and, where available, `total` |
| **Errors** | A JSON `detail`. Application errors include a stable `code`, such as `import.in_progress` or `demo.disabled`, and `params` |
| **Archive scope** | Every endpoint operates within one archive. IDs from another archive are treated as if they did not exist |
| **Dates** | Genealogical dates are objects with a qualifier, a start, an optional end, a calendar and a phrase, as well as their GEDCOM text |
| **Text** | A NUL character or an unpaired surrogate returns 422 with the field name. Names, places, titles, pages, URLs and custom event types are single-line; notes, the biography, descriptions and citation text can have multiple lines |
| **Today** | `X-Timezone` gives the caller's time zone, which is used to calculate birthdays, ages and the current date |

## Common endpoints

| Endpoint | Description |
| --- | --- |
| `GET /api/tokens/whoami` | The account and archive the token belongs to |
| `GET /api/people?q=…` | People whose names match, ignoring case, accents and script |
| `GET /api/people/{id}` | One person with names, events, relatives, sources and suggestions |
| `GET /api/tree` | The tree around a focus person, as shown on the Tree page |
| `GET /api/upcoming` | Upcoming birthdays and anniversaries |
| `GET /api/search?q=…` | People, places and sources by name, and the app's pages |
| `GET /api/export/gedcom` | The archive as GEDCOM: `version=7.0` or `5.5.1`, `with_media`, `keep_locations` ([Export](../guides/export)) |
| `GET /api/imports/active` | Whether an import is running in the archive |
| `GET /api/demo` | Public: whether this instance is a demo, and the time of its next reset |
| `GET /api/ready` | Public: 200 once the app is ready, 503 while disk space is low |
| `GET /api/version` | The running version |
