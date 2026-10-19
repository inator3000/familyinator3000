import { createInatorApiContext, createKitRoutes, type ApiRequestOptions } from '@inator/ui-kit/api'
import type { ApiToken, AuthTokens, LoginInput, RegisterInput, User } from './contracts'

export type * from './contracts'

// Browser refresh sessions are host-only cookies, so the application API is
// intentionally same-origin in production and through Vite's development proxy.
const BASE = '/api'

const apiContext = createInatorApiContext({
  baseUrl: BASE,
  storageNamespace: 'familyinator',
  session: {
    timeoutMs: 15_000,
    paths: ['/auth/me', '/auth/logout', '/auth/revoke-all'],
  },
})
export const {
  transport,
  workspaceStore,
  hasCredentials,
  restoreSession,
  setTokensFromResponse,
  logoutSession,
  revokeAllSessions,
} = apiContext

export function clearTokens() {
  apiContext.clearTokens()
}

async function request<T>(path: string, init: ApiRequestOptions = {}): Promise<T> {
  return transport.request<T>(path, init)
}

// backend-kit's own routes come typed from ui-kit: `/auth/me` and `/invites` without
// workspace context, `/tokens` bound to the active workspace. The type arguments hold the
// kit's copy of both models to this backend's contract.
export const kit = createKitRoutes<User, ApiToken>(transport)

export const api = {
  register: (data: RegisterInput) =>
    request<AuthTokens>('/auth/register', {
      method: 'POST',
      json: data,
      auth: false,
      workspace: false,
    }),
  login: (data: LoginInput) =>
    request<AuthTokens>('/auth/login', {
      method: 'POST',
      json: data,
      auth: false,
      workspace: false,
    }),
}
