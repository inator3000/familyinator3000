import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { installModalRoutes, modalRoute } from '@inator3000/ui-kit/v2'

// Workspaces like thinginator's: the account block switches archives in place (the page
// reads the new archive's data), Settings → Workspace makes a new one and switches to it,
// and a member who is not an owner is offered nothing that manages members.
const server = vi.hoisted(() => ({
  requests: [] as { method: string; path: string; workspace: string | null; body: unknown }[],
  me: null as unknown,
}))
vi.hoisted(() => {
  globalThis.fetch = async (input, init) => {
    const request = input instanceof Request ? input : new Request(String(input), init)
    const url = new URL(request.url, 'https://family.example.test')
    const method = request.method
    const text = init?.body ? String(init.body) : ''
    const headers = new Headers(init?.headers ?? request.headers)
    server.requests.push({
      method,
      path: url.pathname.replace(/^\/api/, ''),
      workspace: headers.get('X-Workspace-ID'),
      body: text ? JSON.parse(text) : null,
    })
    return respond(method, url.pathname.replace(/^\/api/, ''), text)
  }
})

import App from '../../src/App.vue'
import { kit, setTokensFromResponse } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'

const PERSONAL = '019f0000-0000-7000-8000-0000000000a1'
const SHARED = '019f0000-0000-7000-8000-0000000000a2'
const MADE = '019f0000-0000-7000-8000-0000000000a3'

function account(workspaces: { id: string; name: string; role: string; kind: string }[]) {
  return {
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'jordan',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: workspaces.map((one) => ({ ...one, avatar: null })),
    default_workspace_id: PERSONAL,
  }
}

// The Dashboard of an empty archive.
const EMPTY_BOARD = {
  today: '2026-11-28',
  totals: {
    people: 0,
    families: 0,
    events: 0,
    living: 0,
    generations: 0,
    sources: 0,
    first_birth_year: null,
    last_birth_year: null,
  },
  research: {
    missing_parents: 0,
    with_conflicts: 0,
    without_birth_date: 0,
    without_parents: 0,
    without_sources: 0,
    unsourced_events: 0,
    unsourced_names: 0,
    unsourced_facts: 0,
    unsourced_people: 0,
    photo: 0,
  },
  home: null,
  coverage: [],
  recent: [],
}

const member = (role: string, you = false) => ({
  user_id: you ? '019f0000-0000-7000-8000-00000000000a' : '019f0000-0000-7000-8000-00000000000b',
  username: you ? 'jordan' : 'sam',
  role,
  joined_at: '2026-11-01T00:00:00Z',
  last_seen: null,
  avatar: null,
  you,
  personal_owner: false,
  can_remove: false,
  can_change_role: false,
  reasons: { remove: 'Only owners remove members', change_role: 'Only owners change roles' },
})

function respond(method: string, path: string, text: string): Response {
  if (path === '/auth/me') return Response.json(server.me)
  if (path === '/dashboard') return Response.json(EMPTY_BOARD)
  if (path === '/me/tree-settings') return Response.json({})
  if (path === '/version') return new Response(null, { status: 404 })
  if (path === '/workspaces' && method === 'POST') {
    const { name } = JSON.parse(text)
    const me = server.me as ReturnType<typeof account>
    me.workspaces.push({ id: MADE, name, role: 'owner', kind: 'shared', avatar: null })
    return Response.json({ id: MADE, name, kind: 'shared', role: 'owner' })
  }
  const detail = /^\/workspaces\/([^/]+)$/.exec(path)
  if (detail && method === 'GET') {
    const me = server.me as ReturnType<typeof account>
    const one = me.workspaces.find((each) => each.id === detail[1])!
    const owner = one.role === 'owner'
    return Response.json({
      ...one,
      created_at: null,
      members: owner ? [member('owner', true)] : [member('owner'), member(one.role, true)],
      invites: [],
      leave_blocked: one.kind === 'personal' ? 'personal' : null,
      delete_blocked: one.kind === 'personal' ? 'personal' : owner ? null : 'not_owner',
      contents: { people: 3, families: 1, places: 1, sources: 0, media: 0, file_bytes: 0 },
    })
  }
  if (path === '/imports/active') {
    return Response.json({ active: false, job: null, import_id: null, done: 0, total: 0 })
  }
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => {
  server.requests = []
  localStorage.clear()
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  document.body.innerHTML = ''
})

async function openApp(at: string, workspaces: Parameters<typeof account>[0]) {
  setActivePinia(createPinia())
  server.me = account(workspaces)
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: () => import('../../src/views/dashboard/DashboardView.vue') },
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

function buttonNamed(text: string): HTMLButtonElement | undefined {
  return [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
    (one) => one.textContent?.replace(/\s+/g, ' ').trim() === text,
  )
}

function sectionLabels(): string[] {
  const nav = document.body.querySelector('dialog[open] nav')
  return [...(nav?.querySelectorAll<HTMLAnchorElement>('a[href]') ?? [])].map(
    (link) => link.textContent?.trim() ?? '',
  )
}

const TWO = [
  { id: PERSONAL, name: 'Personal', role: 'owner', kind: 'personal' },
  { id: SHARED, name: 'Kovalenko archive', role: 'editor', kind: 'shared' },
]

describe('workspaces', () => {
  it('switching reads the page again in the new archive, without reloading the app', async () => {
    const router = await openApp('/', TWO)
    const dashboardIn = () =>
      server.requests.filter((one) => one.path === '/dashboard').map((one) => one.workspace)
    expect(dashboardIn().at(-1)).toBe(PERSONAL)

    // The account block's menu: the archives to switch between.
    wrapper!.findComponent({ name: 'AppScaffold' }).vm.$emit('select-workspace', SHARED)
    await flushPromises()

    expect(useAuthStore().activeWorkspaceId).toBe(SHARED)
    expect(dashboardIn().at(-1)).toBe(SHARED)
    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('a member who is not an owner gets no Member invites, no invite action and no delete', async () => {
    const router = await openApp('/', TWO)
    useAuthStore().setActiveWorkspace(SHARED)
    await router.push('/settings/members')
    await flushPromises()

    expect(sectionLabels()).toEqual(expect.arrayContaining(['General', 'Members', 'Archive']))
    expect(sectionLabels()).not.toContain('Member invites')
    expect(buttonNamed('+ Invite member')).toBeUndefined()

    await router.push('/settings/general')
    await flushPromises()
    expect(buttonNamed('Delete workspace')?.disabled).toBe(true)
    expect(document.body.textContent).toContain('Only its owners can delete it.')
  })

  it('an owner who makes themselves an editor is offered no invite action at once', async () => {
    const owned = [TWO[0]!, { ...TWO[1]!, role: 'owner' }]
    const router = await openApp('/', owned)
    useAuthStore().setActiveWorkspace(SHARED)
    await router.push('/settings/members')
    await flushPromises()
    expect(buttonNamed('+ Invite member')).toBeDefined()

    // Another owner stays; the server now answers the caller as an editor.
    ;(server.me as ReturnType<typeof account>).workspaces[1]!.role = 'editor'
    const listReads = () =>
      server.requests.filter((one) => one.method === 'GET' && one.path === `/workspaces/${SHARED}`)
        .length
    const readBefore = listReads()
    const { SettingsMembersPage } = await import('@inator3000/ui-kit/v2')
    wrapper!
      .findComponent(SettingsMembersPage)
      .vm.$emit('changed', [member('owner'), member('editor', true)])
    await flushPromises()

    expect(buttonNamed('+ Invite member')).toBeUndefined()
    expect(sectionLabels()).not.toContain('Member invites')
    // The list is read again, so no other row keeps an owner's actions.
    expect(listReads()).toBeGreaterThan(readBefore)
  })

  it('an owner makes a new archive from the Settings switcher and works in it', async () => {
    const router = await openApp('/settings/general', [TWO[0]!])
    expect(sectionLabels()).toContain('Member invites')

    const { newWorkspaceDialogOpen } = await import('@inator3000/ui-kit/v2')
    newWorkspaceDialogOpen.value = true
    await flushPromises()
    const name = document.body.querySelector<HTMLInputElement>('input[aria-label="Name"]')!
    name.value = 'Kovalenko archive'
    name.dispatchEvent(new Event('input'))
    await flushPromises()
    buttonNamed('Create and switch')!.click()
    await flushPromises()

    const made = server.requests.find((one) => one.method === 'POST' && one.path === '/workspaces')
    expect(made?.body).toEqual({ name: 'Kovalenko archive' })
    expect(useAuthStore().activeWorkspaceId).toBe(MADE)
    expect(router.currentRoute.value.fullPath).toBe('/')
    expect(server.requests.filter((one) => one.path === '/dashboard').at(-1)?.workspace).toBe(MADE)
  })
})
