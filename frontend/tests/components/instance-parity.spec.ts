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
import { openSettings } from './settingsDialog'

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
