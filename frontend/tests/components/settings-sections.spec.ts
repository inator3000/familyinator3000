import { flushPromises, type mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Settings is the kit's dialog over the page (/settings/<section>): the
// account, how dates and times are written (the account's, saved on the
// server), API tokens, invites, where the account is signed in, the archive's
// General, Members and Member invites, and the archive's own settings. The real API client runs; only the network under it
// is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { kit, setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import { openSettings } from './settingsDialog'

const WORKSPACE = '019f71aa-0000-7000-8000-0000000000aa'
const AUTO = {
  date_format: 'auto',
  clock: 'auto',
  week_start: 'auto',
  time_zone: null,
  detected_time_zone: 'UTC',
  detected_locale: 'en-US',
}

const misaka = {
  id: '019f71aa-0000-7000-8000-000000000001',
  username: 'misaka',
  email: 'misaka@example.test',
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [{ id: WORKSPACE, name: 'Personal', role: 'owner', kind: 'personal' }],
  default_workspace_id: WORKSPACE,
  preferences: AUTO,
} as unknown as User

const thisBrowser = {
  id: '019f71aa-0000-7000-8000-0000000000c1',
  current: true,
  created_at: '2026-11-20T08:00:00Z',
  last_active_at: '2026-11-27T21:00:00Z',
  expires_at: '2026-12-27T21:00:00Z',
  ip_address: '10.0.0.7',
  user_agent: 'Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0',
  browser: 'Firefox',
  os: 'Linux',
  device: 'desktop',
  auth_method: 'password',
  auth_provider: null,
}
const phone = {
  ...thisBrowser,
  id: '019f71aa-0000-7000-8000-0000000000c2',
  current: false,
  ip_address: '10.0.0.9',
  browser: 'Safari',
  os: 'iOS',
  device: 'mobile',
}

function endpoint(input: unknown): string {
  const url = input instanceof Request ? input.url : String(input)
  return url.replace(/^.*\/api/, '').replace(/\?.*$/, '')
}

function sent(path: string, method: string): Request[] {
  return mocks.fetcher.mock.calls
    .map(
      ([input, init]) =>
        new Request(
          new URL(
            String(input instanceof Request ? input.url : input),
            'https://family.example.test',
          ),
          init,
        ),
    )
    .filter((request) => endpoint(request.url) === path && request.method === method)
}

function sectionLinks(): [string | undefined, string | null][] {
  const nav = document.body.querySelector('dialog[open] nav')
  return [...(nav?.querySelectorAll<HTMLAnchorElement>('a[href]') ?? [])].map((link) => [
    link.textContent?.trim(),
    link.getAttribute('href'),
  ])
}

function settingsText(): string {
  return document.body.querySelector('dialog[open]')?.textContent ?? ''
}

async function signIn() {
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const path = endpoint(input)
    const method = (init?.method ?? 'GET').toUpperCase()
    if (path === '/auth/me') return Response.json(misaka)
    if (path === '/auth/preferences' && method === 'PATCH') {
      return Response.json({ ...AUTO, ...JSON.parse(String(init?.body ?? '{}')) })
    }
    if (path === '/auth/sessions') return Response.json([thisBrowser, phone])
    if (path === '/name-forms') return Response.json({ patronymics: [], surnames: [] })
    if (path === '/research-settings') return Response.json({ off: [] })
    if (path === '/upcoming-settings') {
      return Response.json({
        birthdays: true,
        wedding_anniversaries: true,
        death_anniversaries: true,
        dead_ages: true,
        inexact_dates: true,
      })
    }
    return Response.json([])
  })
  // As the app signs in (the auth store's loadUser): /auth/me, which brings
  // the account's preferences.
  useAuthStore().applyUser(await kit.me())
  await flushPromises()
}

describe('Settings', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    mocks.fetcher.mockReset()
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('lists its sections, each at its own address', async () => {
    await signIn()
    ;({ wrapper } = await openSettings('account'))

    expect(sectionLinks()).toEqual([
      ['Account', '/settings/account'],
      ['Preferences', '/settings/preferences'],
      ['Notifications', '/settings/notifications'],
      ['API tokens', '/settings/tokens'],
      ['Invites', '/settings/invites'],
      ['Sessions', '/settings/sessions'],
      // Workspace: the archive's General and Members, an owner's Member invites, and
      // the archive's own settings.
      ['General', '/settings/general'],
      ['Members', '/settings/members'],
      ['Member invites', '/settings/member-invites'],
      ['Archive', '/settings/archive'],
    ])
  })

  it('shows the account’s picture on Account', async () => {
    misaka.avatar_url = 'https://family.example.test/misaka.png'
    try {
      await signIn()
      ;({ wrapper } = await openSettings('account'))

      const pictures = [...document.body.querySelectorAll<HTMLImageElement>('dialog[open] img')]
      expect(pictures.map((one) => one.getAttribute('src'))).toContain(misaka.avatar_url)
    } finally {
      misaka.avatar_url = null
    }
  })

  it('keeps the archive’s own settings and the export under Archive, not the import or the tree’s', async () => {
    await signIn()
    ;({ wrapper } = await openSettings('archive'))

    const text = settingsText()
    for (const card of ['Name forms', 'Research suggestions', 'Upcoming dates', 'Export GEDCOM']) {
      expect(text).toContain(card)
    }
    expect(text).not.toContain('How the tree opens on every device')
    expect(text).not.toContain('Import GEDCOM')
  })

  it('saves a date and time preference to the account', async () => {
    await signIn()
    ;({ wrapper } = await openSettings('preferences'))

    const clock = document.body.querySelector('[role="radiogroup"][aria-label="Time format"]')
    const h24 = [...(clock?.querySelectorAll<HTMLButtonElement>('[role="radio"]') ?? [])].find(
      (one) => one.textContent?.includes('24'),
    )
    if (!h24) throw new Error('Preferences has no 24-hour choice')
    h24.click()
    await flushPromises()

    const saves = sent('/auth/preferences', 'PATCH')
    expect(saves.length).toBeGreaterThan(0)
    expect(await saves.at(-1)?.json()).toMatchObject({ clock: '24h' })
  })

  it('lists where the account is signed in and signs out another device', async () => {
    await signIn()
    ;({ wrapper } = await openSettings('sessions'))

    const text = settingsText()
    expect(text).toContain('Firefox')
    expect(text).toContain('Safari')
    expect(text).toContain('This device')
    // The phone's row: the smallest block holding its Sign out and its name.
    const signOut = [...document.body.querySelectorAll<HTMLButtonElement>('dialog[open] button')]
      .filter((one) => one.textContent?.trim() === 'Sign out')
      .find((one) => {
        let row: HTMLElement | null = one.parentElement
        while (row && !row.textContent?.includes('Safari')) row = row.parentElement
        return !!row && !row.textContent?.includes('Firefox')
      })
    if (!signOut) throw new Error('the other session has no Sign out')
    signOut.click()
    await flushPromises()

    expect(sent(`/auth/sessions/${phone.id}`, 'DELETE')).toHaveLength(1)
  })
})
