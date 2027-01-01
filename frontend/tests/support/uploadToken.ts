// Synthetic browser access token: a refresh changes the bearer, not the session.
export function uploadToken(sid = 'session-one', sub = 'member', issued = 1) {
  return `test.${btoa(JSON.stringify({ sub, sid, iat: issued })).replace(/=+$/, '')}.test`
}
