import { flushPromises, type mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

/**
 * Thinginator parity in Family's Settings: Instance (Users, Registration) is an
 * admin's only; invites are listed by their FAMILY prefix and last four
 * characters, never a whole code; the account's uploaded
 * picture shows before its older picture link, and Account offers an upload.
 * The real API client and auth store run; only the network under them is
 * replaced.
 */
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

vi.mock('@inator3000/ui-kit/v2', async (original) => ({
  ...(await original<typeof import('@inator3000/ui-kit/v2')>()),
  useToast: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

import { disconnectAccountPreferences } from '@inator3000/ui-kit/v2'
import { useAuthStore } from '../../src/stores/auth'
import { openSettings, overSettings } from './settingsDialog'

const WORKSPACE = '019f71aa-0000-7000-8000-0000000000a1'
const LINK = 'https://family.example.test/avatars/alice.png'
const UPLOADED = '/api/avatars/019f71aa-0000-7000-8000-000000000001/abc'

function account(isAdmin: boolean, avatar: string | null) {
  return {
    id: '019f71aa-0000-7000-8000-000000000001',
    username: 'alice',
    email: 'alice@example.test',
    avatar_url: LINK,
    avatar,
    locale: 'en-US',
    is_admin: isAdmin,
    workspaces: [
      { id: WORKSPACE, name: 'Personal', role: 'owner', kind: 'personal', avatar: null },
    ],
    default_workspace_id: WORKSPACE,
    preferences: {
      date_format: 'auto',
      clock: 'auto',
      week_start: 'auto',
      time_zone: null,
      detected_time_zone: null,
      detected_locale: null,
    },
  }
}

// What the server lists: invites kept hashed, `code: null` and the last four characters.
const hashedInvite = {
  id: '019f71aa-0000-7000-8000-0000000000bb',
  code: null,
  hint: 'K7Q2',
  note: 'for a cousin',
  status: 'unused',
  created_at: '2026-11-28T12:00:00Z',
  expires: '2026-12-05T12:00:00Z',
  expires_at: '2026-12-05T12:00:00Z',
  used_at: null,
  used_by: null,
  revoked_at: null,
}

// Another account of the instance, as Settings → Users lists it.
const dariia = {
  id: '019f71aa-0000-7000-8000-0000000000cc',
  username: 'dariia',
  email: null,
  avatar: null,
  avatar_url: null,
  is_admin: false,
  disabled_at: null,
  created_at: '2026-11-01T12:00:00Z',
}

function endpoint(input: unknown): string {
  return String(input instanceof Request ? input.url : input).replace(/^.*\/api/, '')
}

async function signIn(isAdmin: boolean, avatar: string | null = null) {
  setActivePinia(createPinia())
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const path = endpoint(input)
    const method = String(init?.method ?? 'GET').toUpperCase()
    if (path === '/auth/login') return Response.json({ access_token: 'this-tab-access-token' })
    if (path === '/auth/me') return Response.json(account(isAdmin, avatar))
    if (path === '/invites' && method === 'GET') return Response.json([hashedInvite])
    if (path === '/invites/settings') return Response.json({ can_create: true })
    if (path === '/admin/users') return Response.json([account(true, avatar), dariia])
    if (path === `/admin/users/${dariia.id}/password-reset`)
      return Response.json({ code: 'reset-code-1', expires_at: '2026-12-23T12:00:00Z' })
    if (path === '/auth/preferences')
      return Response.json({ ...account(isAdmin, avatar).preferences })
    return Response.json([])
  })
  await useAuthStore().login('alice', 'synthetic-test-password')
}

function sectionLabels(): string[] {
  const nav = document.body.querySelector('dialog[open] nav')
  return [...(nav?.querySelectorAll<HTMLAnchorElement>('a[href]') ?? [])].map(
    (link) => link.textContent?.trim() ?? '',
  )
}

describe('Thinginator parity in Settings', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    disconnectAccountPreferences()
  })

  it('offers Users and Registration (Instance) to an admin only', async () => {
    await signIn(false)
    ;({ wrapper } = await openSettings('account'))
    expect(sectionLabels()).not.toContain('Users')
    expect(sectionLabels()).not.toContain('Registration')
    wrapper.unmount()
    document.body.innerHTML = ''

    await signIn(true)
    ;({ wrapper } = await openSettings('account'))
    expect(sectionLabels()).toEqual(expect.arrayContaining(['Users', 'Registration']))
  })

  // A password reset for a stolen account leaves its API tokens working unless the admin says so.
  it("asks an admin who resets a password whether to end the account's API tokens too", async () => {
    await signIn(true)
    ;({ wrapper } = await openSettings('users'))
    await flushPromises()
    const press = async (find: () => HTMLElement | undefined, what: string) => {
      const target = find()
      if (!target) throw new Error(`no ${what}`)
      target.click()
      await flushPromises()
    }
    const buttons = () => [
      ...document.body.querySelectorAll<HTMLElement>('button, [role="menuitem"]'),
    ]
    const row = [...document.body.querySelectorAll('tr')].find((one) =>
      one.textContent?.includes('dariia'),
    )
    await press(
      () => row?.querySelector<HTMLElement>('button[aria-haspopup="menu"]') ?? undefined,
      "menu on dariia's row",
    )
    await press(
      () => buttons().find((one) => one.textContent?.trim() === 'Reset password'),
      'Reset password in the menu',
    )
    await press(
      () => overSettings()?.querySelector<HTMLElement>('input[role="switch"]') ?? undefined,
      'switch for the API tokens',
    )
    await press(
      () => buttons().find((one) => one.textContent?.trim() === 'Create reset link'),
      'Create reset link',
    )

    const [input, init] = mocks.fetcher.mock.calls.find(([one]) =>
      endpoint(one).endsWith('/password-reset'),
    ) as [RequestInfo, RequestInit?]
    const sent = input instanceof Request ? input : new Request(`https://family.test${input}`, init)
    expect(await sent.json()).toEqual({ revoke_api_tokens: true })
  })

  it('lists an invite by its FAMILY prefix and last four characters, never a whole code', async () => {
    await signIn(false)
    ;({ wrapper } = await openSettings('invites'))
    await flushPromises()

    expect(document.body.textContent).toContain('FAMILY-••••-••••-K7Q2')
    expect(document.body.textContent).not.toContain('WI-')
  })

  it('shows the uploaded picture before the older picture link and offers an upload', async () => {
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:family/uploaded')
    await signIn(false, UPLOADED)
    ;({ wrapper } = await openSettings('account'))
    await flushPromises()

    const shown = [...document.body.querySelectorAll<HTMLImageElement>('dialog[open] img')].map(
      (img) => img.getAttribute('src'),
    )
    // The upload is loaded through the API (it answers only with the token) and shown as an
    // object URL; the older link is not shown.
    const requested = mocks.fetcher.mock.calls.map(([input]) => endpoint(input))
    expect(requested).toContain(UPLOADED.replace(/^\/api/, ''))
    expect(shown).toContain('blob:family/uploaded')
    expect(shown).not.toContain(LINK)
    // A picture to change or remove, through the kit's cropping upload.
    expect(document.body.querySelector('dialog[open] input[type="file"]')).not.toBeNull()
    // Change and Remove live in the avatar's menu (ui-kit 2.47.0).
    document.body
      .querySelector<HTMLElement>('dialog[open] button[aria-label="Change photo"]')
      ?.click()
    await flushPromises()
    const items = [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')].map(
      (item) => item.textContent?.replace(/\s+/g, ' ').trim(),
    )
    expect(items).toEqual(expect.arrayContaining(['Upload photo', 'Remove photo']))
  })
})
