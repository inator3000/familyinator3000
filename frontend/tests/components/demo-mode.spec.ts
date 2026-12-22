// A public demo (FAMILY_DEMO=1 on the server): every page says the data is
// reset on a schedule and when next, the sign-in page offers the shared
// account with one button and no sign-up, and the upload controls, the
// GEDCOM import and the shared account's own settings are off with a reason.
// With the server's demo off, none of it shows.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

type Sent = { method: string; path: string; body: unknown }
const server = vi.hoisted(() => ({
  demo: { enabled: false } as Record<string, unknown>,
  loginStatus: 200,
  sent: [] as Sent[],
}))
const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
const ME = {
  id: '019f0000-0000-7000-8000-00000000000d',
  username: 'demo',
  email: null,
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [{ id: WORKSPACE, kind: 'shared', name: 'Косачі й Драгоманови', role: 'owner' }],
  default_workspace_id: WORKSPACE,
}
globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
  const request = input instanceof Request ? input : null
  const url = new URL(request ? request.url : String(input), 'http://localhost')
  const method = (request?.method ?? init?.method ?? 'GET').toUpperCase()
  const text = request ? await request.clone().text() : (init?.body as string | undefined)
  let body: unknown
  try {
    body = text ? JSON.parse(text) : undefined
  } catch {
    body = text
  }
  server.sent.push({ method, path: url.pathname, body })
  if (url.pathname === '/api/demo') return Response.json(server.demo)
  if (url.pathname === '/api/auth/login') {
    if (server.loginStatus === 401) {
      return Response.json(
        { detail: { code: 'auth.invalid_credentials', message: 'Invalid username or password' } },
        { status: 401 },
      )
    }
    if (server.loginStatus !== 200) {
      return Response.json({ detail: 'Server error' }, { status: server.loginStatus })
    }
    return Response.json({ access_token: 'token', token_type: 'bearer' })
  }
  if (url.pathname === '/api/auth/me') return Response.json(ME)
  if (url.pathname === `/api/workspaces/${WORKSPACE}`) {
    return Response.json({
      ...ME.workspaces[0],
      created_at: null,
      members: [],
      invites: [],
      leave_blocked: null,
      delete_blocked: null,
      contents: { people: 3, families: 1, places: 1, sources: 0, media: 0, file_bytes: 0 },
    })
  }
  if (url.pathname === '/api/imports/active') {
    return Response.json({ active: false, job: null, import_id: null, done: 0, total: 0 })
  }
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

const ON = {
  enabled: true,
  reset_minutes: 60,
  next_reset_at: '2026-12-08T15:00:00Z',
  username: 'demo',
  password: 'familyinator3000',
  credits: [
    { what: 'Family data', label: 'Wikidata (CC0)', url: 'https://www.wikidata.org/' },
    {
      what: 'portraits',
      label: 'Wikimedia Commons (public domain)',
      url: 'https://commons.wikimedia.org/',
    },
  ],
}

let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => {
  vi.resetModules()
  setActivePinia(createPinia())
  server.sent = []
  server.loginStatus = 200
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  document.body.innerHTML = ''
})

async function openLogin() {
  const LoginView = (await import('../../src/views/auth/LoginView.vue')).default
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<p>home page</p>' } },
      { path: '/login', component: LoginView },
      { path: '/register', component: { template: '<p>register</p>' } },
    ],
  })
  await router.push('/login')
  wrapper = mount(
    { components: { RouterView }, template: '<RouterView />' },
    { attachTo: document.body, global: { plugins: [router] } },
  )
  await flushPromises()
  return router
}

const input = (name: string) =>
  [...document.body.querySelectorAll<HTMLInputElement>('input')].find((one) =>
    one.closest('label, .ik-field')?.textContent?.includes(name),
  )
async function pressSignIn() {
  document.body
    .querySelector('form')
    ?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
  await flushPromises()
}
const signInText = () => document.body.textContent ?? ''

describe('demo sign-in', () => {
  it('fills in nothing and says nothing of a demo while the server says it is off', async () => {
    server.demo = { enabled: false }
    await openLogin()
    expect(input('Username')?.value).toBe('')
    expect(input('Password')?.value).toBe('')
    expect(document.body.querySelector('[data-testid="demo-sign-in"]')).toBeNull()
    expect(document.body.textContent).toContain('use an invite')
    expect(document.body.textContent).not.toContain('familyinator3000')
  })

  it('comes filled in with the shared account, says so, and Sign in alone signs in', async () => {
    server.demo = ON
    const router = await openLogin()
    expect(input('Username')?.value).toBe('demo')
    expect(input('Password')?.value).toBe('familyinator3000')
    const offer = document.body.querySelector('[data-testid="demo-sign-in"]')
    expect(offer?.textContent).toContain('familyinator3000')
    expect(offer?.textContent).toContain(
      "Demo — data resets every hour; don't enter anything private. Next reset at",
    )
    expect(document.body.textContent).not.toContain('use an invite')
    // The server's credits, each with its link, the separators as text.
    expect(
      [...(offer?.querySelectorAll('a') ?? [])].map((one) => [
        one.textContent,
        one.getAttribute('href'),
      ]),
    ).toEqual([
      ['Wikidata (CC0)', 'https://www.wikidata.org/'],
      ['Wikimedia Commons (public domain)', 'https://commons.wikimedia.org/'],
    ])
    expect(
      offer
        ?.querySelector('[data-testid="demo-credits"]')
        ?.textContent?.replace(/\s+/g, ' ')
        .trim(),
    ).toBe('Family data: Wikidata (CC0); portraits: Wikimedia Commons (public domain).')
    await pressSignIn()
    const login = server.sent.find((one) => one.path === '/api/auth/login')
    expect(login?.body).toEqual({ username: 'demo', password: 'familyinator3000' })
    expect(router.currentRoute.value.path).toBe('/')
  })

  it('says the demo is being reset when its password is refused while the seed loads', async () => {
    server.demo = ON
    server.loginStatus = 401
    const router = await openLogin()
    await pressSignIn()
    expect(signInText()).toContain('The demo is being reset; try again in a minute.')
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('keeps the wrong-password line for an account typed over the shared one', async () => {
    server.demo = ON
    server.loginStatus = 401
    await openLogin()
    const password = input('Password')!
    password.value = 'something-else'
    password.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    await pressSignIn()
    expect(signInText()).not.toContain('The demo is being reset')
    expect(signInText()).toContain('Invalid username or password')
  })

  it('counts resets from midnight UTC and names the next one', async () => {
    const { demoBannerText, demoNoticeText, nextReset } = await import('../../src/lib/demo')
    expect(nextReset(new Date('2026-12-08T13:59:59Z'), 60).toISOString()).toBe(
      '2026-12-08T14:00:00.000Z',
    )
    expect(nextReset(new Date('2026-12-08T23:30:00Z'), 180).toISOString()).toBe(
      '2026-12-09T00:00:00.000Z',
    )
    const hhmm = (at: Date) => at.toISOString().slice(11, 16)
    expect(
      demoBannerText({ ...ON, reset_minutes: 120 }, new Date('2026-12-08T13:10:00Z'), hhmm),
    ).toBe("Demo — data resets every 2 hours; don't enter anything private. Next reset at 14:00.")
    expect(demoNoticeText(ON, new Date('2026-12-08T13:10:00Z'), hhmm)).toBe(
      'Demo · resets hourly · next at 14:00',
    )
  })
})

async function openApp(path = '/') {
  const App = (await import('../../src/App.vue')).default
  const { useAuthStore } = await import('../../src/stores/auth')
  useAuthStore().applyUser(ME as never)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:rest(.*)*', component: { template: '<p class="the-page">page</p>' } }],
  })
  await router.push(path)
  wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
}

describe('demo notice in the frame', () => {
  it('is a line in the sidebar above the account, with its credits', async () => {
    server.demo = ON
    await openApp()
    const sidebar = document.body.querySelector('aside')
    const notice = sidebar?.querySelector('[data-testid="demo-notice"]')
    expect(notice?.textContent).toMatch(/Demo · resets hourly · next at /)
    expect(notice?.getAttribute('title')).toContain("don't enter anything private")
    const credits = notice?.querySelector('[data-testid="demo-credits"]')
    expect(credits?.textContent?.replace(/\s+/g, ' ').trim()).toBe(
      'Credits: Wikidata (CC0) · Wikimedia Commons (public domain)',
    )
    expect(
      [...(credits?.querySelectorAll('a') ?? [])].map((one) => one.getAttribute('title')),
    ).toEqual(['Family data', 'portraits'])
    expect(document.body.querySelectorAll('[data-testid="demo-notice"]')).toHaveLength(1)
  })

  it('is not there when the server says the demo is off', async () => {
    server.demo = { enabled: false }
    await openApp()
    expect(document.body.querySelector('[data-testid="demo-notice"]')).toBeNull()
  })
})

async function openSettingsPage(section: string, info: Record<string, unknown>, me: object = ME) {
  const { demo } = await import('../../src/lib/demo')
  demo.value = info as never
  const { useAuthStore } = await import('../../src/stores/auth')
  useAuthStore().applyUser(me as never)
  const { openSettings } = await import('./settingsDialog')
  wrapper = (await openSettings(section)).wrapper
}

describe('demo settings', () => {
  it.each([
    ['tokens', 'API tokens are off in the demo.'],
    ['sessions', 'The demo account is shared, so its sign-ins are not listed here.'],
    ['invites', 'Invites are off in the demo: it has one shared account.'],
    ['members', 'Members are off in the demo: it has one shared account.'],
    ['notifications', "Notifications don't leave the demo"],
  ])('%s says it is off in the demo', async (section, words) => {
    await openSettingsPage(section, ON)
    expect(document.body.querySelector('[data-testid="demo-off"]')?.textContent).toContain(words)
  })

  it.each(['users', 'registration'])(
    'Instance → %s says it is off in the demo, should the shared account be an admin',
    async (section) => {
      await openSettingsPage(section, ON, { ...ME, is_admin: true })
      expect(document.body.querySelector('[data-testid="demo-off"]')?.textContent).toContain(
        "The instance's administration is off in the demo.",
      )
    },
  )

  it('offers no password change or picture on the shared account', async () => {
    await openSettingsPage('account', ON)
    expect(document.body.textContent).toContain('Shared demo account')
    expect(document.body.textContent).not.toContain('Change password')
  })

  it('keeps every settings page as it is while the demo is off', async () => {
    await openSettingsPage('tokens', { enabled: false })
    expect(document.body.querySelector('[data-testid="demo-off"]')).toBeNull()
    expect(document.body.textContent).toContain('API tokens')
  })

  // The workspace switcher in the dialog's heading.
  const offersNewWorkspace = () =>
    [...document.body.querySelectorAll('dialog [role="menuitem"]')].some((one) =>
      one.textContent?.includes('New workspace'),
    )
  async function openGeneral(info: Record<string, unknown>) {
    await openSettingsPage('general', info)
    await vi.waitFor(() => expect(document.body.textContent).not.toContain('Loading the workspace'))
  }
  const renaming = () =>
    [...document.body.querySelectorAll<HTMLInputElement>('dialog input')].find(
      (one) => one.value === ME.workspaces[0]!.name && !one.disabled && !one.readOnly,
    )

  it('offers no rename and no new workspace, and says why', async () => {
    await openGeneral(ON)
    expect(document.body.textContent).toContain("Workspaces can't be renamed in the demo")
    expect(renaming()).toBeUndefined()
    expect(offersNewWorkspace()).toBe(false)
  })

  it('offers both while the demo is off', async () => {
    await openGeneral({ enabled: false })
    expect(document.body.textContent).not.toContain("can't be renamed")
    expect(renaming()).toBeDefined()
    expect(offersNewWorkspace()).toBe(true)
  })

  it('offers the password change on an ordinary account', async () => {
    await openSettingsPage('account', { enabled: false })
    expect(document.body.textContent).toContain('Change password')
    expect(document.body.textContent).not.toContain('Shared demo account')
  })
})

describe('demo uploads', () => {
  it('the upload window takes no files and says why', async () => {
    const { demo } = await import('../../src/lib/demo')
    demo.value = ON as never
    const UploadDrawer = (await import('../../src/components/UploadDrawer.vue')).default
    wrapper = mount(UploadDrawer, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="demo-off"]')?.textContent).toContain(
      'Uploads are off in the demo.',
    )
    expect(document.body.querySelector('input[type="file"]')).toBeNull()
  })

  it('the GEDCOM import takes no file and says why', async () => {
    const { demo } = await import('../../src/lib/demo')
    demo.value = ON as never
    const { signInAs } = await import('../support/signIn')
    signInAs('owner')
    const ImportDialog = (await import('../../src/components/imports/ImportDialog.vue')).default
    wrapper = mount(ImportDialog, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="demo-off"]')?.textContent).toContain(
      'GEDCOM import is off in the demo',
    )
    expect(document.body.querySelector('input[type="file"]')).toBeNull()
  })

  it('the upload window takes files while the demo is off', async () => {
    const UploadDrawer = (await import('../../src/components/UploadDrawer.vue')).default
    wrapper = mount(UploadDrawer, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="demo-off"]')).toBeNull()
    expect(document.body.querySelector('input[type="file"]')).not.toBeNull()
  })
})
