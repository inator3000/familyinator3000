import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { installModalRoutes, modalRoute } from '@inator3000/ui-kit/v2'

// Account and workspace pictures (backend-kit avatars) are served only with the
// API's Bearer token, which an <img src> cannot send: GET /api/avatars/… answers
// 401 to a plain <img>. The app's pictures must load through its transport, with
// the token, and show as object URLs: in the sidebar's account block and in
// Settings (Account, General).
const TOKEN = 'this-tab-access-token'
const USER = '019f0000-0000-7000-8000-00000000000a'
const WORKSPACE = '019f0000-0000-7000-8000-0000000000a1'
const ACCOUNT_PICTURE = `/api/avatars/${USER}/3f2a9c`
const WORKSPACE_PICTURE = `/api/workspaces/${WORKSPACE}/avatar/71bd04`

const server = vi.hoisted(() => ({
  pictures: [] as { path: string; authorization: string | null }[],
  // The account's own picture (an upload) and its picture link (`avatar_url`, set through
  // PATCH /auth/me: an absolute https URL elsewhere).
  account: { avatar: null as string | null, avatar_url: null as string | null },
}))
vi.hoisted(() => {
  globalThis.fetch = async (input, init) => {
    const request = input instanceof Request ? input : new Request(String(input), init)
    const url = new URL(request.url, 'https://family.example.test')
    const headers = new Headers(init?.headers ?? request.headers)
    return respond(url.pathname, headers.get('Authorization'))
  }
})

import App from '../../src/App.vue'
import { kit, setTokensFromResponse } from '../../src/api/client'
import { images } from '../../src/lib/media'
import { useAuthStore } from '../../src/stores/auth'

const isPicture = (path: string) => /^\/api\/(avatars\/|workspaces\/[^/]+\/avatar\/)/.test(path)

function respond(pathname: string, authorization: string | null): Response {
  if (isPicture(pathname)) {
    // As backend-kit's routes: the Bearer token or nothing.
    server.pictures.push({ path: pathname, authorization })
    if (authorization !== `Bearer ${TOKEN}`) {
      return Response.json({ detail: 'Not authenticated' }, { status: 401 })
    }
    return new Response(new Blob([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], { type: 'image/png' }))
  }
  const path = pathname.replace(/^\/api/, '')
  if (path === '/auth/me') {
    return Response.json({
      id: USER,
      username: 'jordan',
      email: null,
      avatar_url: server.account.avatar_url,
      avatar: server.account.avatar,
      locale: 'en',
      is_admin: false,
      workspaces: [
        {
          id: WORKSPACE,
          name: 'Personal',
          role: 'owner',
          kind: 'personal',
          avatar: WORKSPACE_PICTURE,
        },
      ],
      default_workspace_id: WORKSPACE,
    })
  }
  if (path === '/version') return new Response(null, { status: 404 })
  if (path === `/workspaces/${WORKSPACE}`) {
    return Response.json({
      id: WORKSPACE,
      name: 'Personal',
      role: 'owner',
      kind: 'personal',
      avatar: WORKSPACE_PICTURE,
      created_at: null,
      members: [],
      invites: [],
      leave_blocked: 'personal',
      delete_blocked: 'personal',
      contents: { people: 0, families: 0, places: 0, sources: 0, media: 0, file_bytes: 0 },
    })
  }
  if (path === '/imports/active') {
    return Response.json({ active: false, job: null, import_id: null, done: 0, total: 0 })
  }
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

let wrapper: ReturnType<typeof mount> | undefined
const loaded = new Map<string, Blob>()

beforeEach(() => {
  server.pictures = []
  server.account = { avatar: ACCOUNT_PICTURE, avatar_url: null }
  // Each test starts with nothing cached, as after a sign-in.
  images.clear()
  loaded.clear()
  localStorage.clear()
  let made = 0
  vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
    const objectUrl = `blob:family/${++made}`
    loaded.set(objectUrl, blob as Blob)
    return objectUrl
  })
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  document.body.innerHTML = ''
})

async function openApp(at: string) {
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: TOKEN })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      modalRoute('/settings/:rest(.*)*', { fallback: '/' }),
      { path: '/:p(.*)*', component: { template: '<p />' } },
    ],
  })
  installModalRoutes(router)
  await router.push(at)
  useAuthStore().applyUser(await kit.me())
  wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
  return router
}

const imageSources = (root: ParentNode = document.body) =>
  [...root.querySelectorAll<HTMLImageElement>('img')].map((one) => one.getAttribute('src') ?? '')

/** Every picture request carried the token, and every picture shown is a loaded object URL. */
function expectPicturesThroughTheTransport() {
  expect(server.pictures.length).toBeGreaterThan(0)
  for (const one of server.pictures) expect(one.authorization).toBe(`Bearer ${TOKEN}`)
  for (const src of imageSources()) {
    expect(src, 'no <img> points at an API picture it cannot fetch').not.toMatch(/\/api\//)
  }
}

describe('account and workspace pictures', () => {
  it('the account block shows the account picture loaded with the token', async () => {
    await openApp('/')

    expect(server.pictures.map((one) => one.path)).toContain(ACCOUNT_PICTURE)
    expectPicturesThroughTheTransport()
    const shown = imageSources().filter((src) => src.startsWith('blob:'))
    expect(shown.length).toBeGreaterThan(0)
    expect(shown.every((src) => loaded.get(src)?.type === 'image/png')).toBe(true)
  })

  it('Settings → Account shows the account picture loaded with the token', async () => {
    await openApp('/settings/account')
    const dialog = document.body.querySelector('dialog[open]')
    expect(dialog).not.toBeNull()

    expectPicturesThroughTheTransport()
    expect(imageSources(dialog!).some((src) => src.startsWith('blob:'))).toBe(true)
  })

  it('Settings → General shows the workspace picture loaded with the token', async () => {
    await openApp('/settings/general')
    const dialog = document.body.querySelector('dialog[open]')
    expect(dialog).not.toBeNull()

    expect(server.pictures.map((one) => one.path)).toContain(WORKSPACE_PICTURE)
    expectPicturesThroughTheTransport()
    expect(imageSources(dialog!).some((src) => src.startsWith('blob:'))).toBe(true)
  })

  it('an account with only a picture link elsewhere shows that link as it is', async () => {
    // The transport sends the API's credentials to the API only, so a picture on another
    // site is no request of its: the <img> loads it itself, as before.
    const LINK = 'https://pictures.example.org/jordan.png'
    server.account = { avatar: null, avatar_url: LINK }
    await openApp('/settings/account')

    const dialog = document.body.querySelector('dialog[open]')
    expect(imageSources(dialog!)).toContain(LINK)
    expect(imageSources().filter((src) => src === LINK).length).toBeGreaterThan(1)
  })
})
