import { createInatorApiContext, createKitRoutes, type ApiRequestOptions } from '@inator/ui-kit/api'
import type {
  ApiToken,
  AuthTokens,
  Dashboard,
  HomePerson,
  LoginInput,
  Person,
  PersonDeleted,
  PersonInput,
  PersonListQuery,
  PersonPage,
  RegisterInput,
  RelativeAdded,
  RelativeInput,
  Tree,
  TreeQuery,
  User,
} from './contracts'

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
  people: (query: PersonListQuery, init: ApiRequestOptions = {}) =>
    request<PersonPage>('/people', { ...init, query }),
  person: (id: string, init: ApiRequestOptions = {}) => request<Person>(`/people/${id}`, init),
  createPerson: (data: PersonInput) => request<Person>('/people', { method: 'POST', json: data }),
  deletePerson: (id: string) => request<PersonDeleted>(`/people/${id}`, { method: 'DELETE' }),
  addRelative: (id: string, data: RelativeInput) =>
    request<RelativeAdded>(`/people/${id}/relatives`, { method: 'POST', json: data }),
  tree: (query: TreeQuery, init: ApiRequestOptions = {}) =>
    request<Tree>('/tree', { ...init, query }),
  homePerson: (init: ApiRequestOptions = {}) => request<HomePerson>('/me/home-person', init),
  setHomePerson: (personId: string) =>
    request<HomePerson>('/me/home-person', { method: 'PUT', json: { person_id: personId } }),
  dashboard: (init: ApiRequestOptions = {}) => request<Dashboard>('/dashboard', init),
}
