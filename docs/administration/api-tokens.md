# API tokens

Your own scripts can use the same HTTP API the web app uses, with an API
token. A token acts as your account in one archive.

![Settings → API tokens](/screenshots/desktop-tokens.webp){.shot}

## Create a token

1. Open **Settings → API tokens** and create a token.
2. Give it a name, and choose when it expires: 90 days by default, a number
   of days or years, or never.
3. Choose the archive it acts in (the open one is preselected).
4. Copy the token, which starts with `family_`. It is shown only once.

Making a token does not ask for your password: an account that signs in only
through single sign-on has none.

A token has your role in its archive: a viewer's token can only read.

## Manage tokens

The list in **Settings → API tokens** shows your tokens for every archive you
are in, when each expires and when it was last used. Revoke a token there.

Tokens also stop working when:

- you leave the archive they act in;
- an admin disables your account.

## Call the API

Send the token in the `X-API-Token` header:

```bash
TOKEN=family_...
curl -H "X-API-Token: $TOKEN" https://family.example.com/api/tokens/whoami
```

`whoami` says which account and archive the token acts for. Every other
route then acts in that archive:

```bash
# People whose names match, in any script, 50 at a time (follow next_cursor for more)
curl -G -H "X-API-Token: $TOKEN" https://family.example.com/api/people \
  --data-urlencode 'q=Kosach' --data-urlencode 'limit=50'

# The whole archive as GEDCOM 7.0
curl -H "X-API-Token: $TOKEN" -o family.ged \
  'https://family.example.com/api/export/gedcom?version=7.0'
```

Every route is in the [API reference](../reference/api).

::: details Token routes
Tokens are managed with a signed-in session only: `POST /api/tokens` takes
`name`, `expiresIn` (`"<n>d"`, `"<n>y"` or `"never"`, `"90d"` by default)
and an optional `workspaceId`; `GET /api/tokens` lists them;
`DELETE /api/tokens/{id}` revokes one. A `currentPassword` sent by an older
script is ignored.
:::
