# API tokens

Your own scripts can use the same HTTP API as the web app, authenticated
with an API token. A token acts on behalf of your account in one archive.

<ExampleSwitch />

<Shot name="desktop-tokens" alt="Settings → API tokens" />

## Create a token

1. Open **Settings → API tokens** and create a token.
2. Give it a name, and choose when it expires: 90 days by default, a number
   of days or years, or never.
3. Choose the archive the token applies to (the current archive is preselected).
4. Copy the token, which starts with `family_`. It is shown only once.

Creating a token does not require your password, because an account that
only signs in through single sign-on does not have one.

A token has the same role as you in its archive: a viewer's token is
read-only.

## Manage tokens

The list in **Settings → API tokens** shows your tokens for all archives you
belong to, with their expiry dates and when they were last used. You can
revoke a token from this list.

Tokens also stop working when:

- you leave the archive they apply to;
- an admin disables your account.

## Call the API

Send the token in the `X-API-Token` header:

```bash
TOKEN=family_...
curl -H "X-API-Token: $TOKEN" https://family.example.com/api/tokens/whoami
```

`whoami` returns the account and archive the token belongs to. All other
endpoints operate on that archive:

```bash
# People whose names match, in any script, 50 at a time (follow next_cursor for more)
curl -G -H "X-API-Token: $TOKEN" https://family.example.com/api/people \
  --data-urlencode 'q=Kosach' --data-urlencode 'limit=50'

# The whole archive as GEDCOM 7.0
curl -H "X-API-Token: $TOKEN" -o family.ged \
  'https://family.example.com/api/export/gedcom?version=7.0'
```

### Change a record someone else may be editing

People, families, events, places, sources, repositories, photo details and
name-form rules come with a `version`. Send it back unchanged as
`seen_version` with a `PATCH`, and the change is saved only if nobody has
changed the record since you read it:

```bash
curl -X PATCH -H "X-API-Token: $TOKEN" -H 'Content-Type: application/json' \
  https://family.example.com/api/people/$ID \
  -d '{"biography": "Born in Lubny", "seen_version": "2026-12-22T17:04:05.123456Z"}'
```

Otherwise nothing is saved and the answer is `409` with the code
`record_changed`, who changed the record (`changed_by`, null if the account
no longer exists) and when (`changed_at`). Read the record again and repeat
the change. `seen_version` is optional: without it the change is always saved.

All endpoints are listed in the [API reference](../reference/api).

::: details Token endpoints
Tokens can only be managed from a signed-in session: `POST /api/tokens` takes
`name`, `expiresIn` (`"<n>d"`, `"<n>y"` or `"never"`, `"90d"` by default)
and an optional `workspaceId`; `GET /api/tokens` lists them;
`DELETE /api/tokens/{id}` revokes one. A `currentPassword` field sent by
older scripts is ignored.
:::
