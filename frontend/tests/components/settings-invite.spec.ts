import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// An invite's lifetime is the server's (backend-kit 2.0 INVITE_TTL_DAYS, 7 days
// unset): the dialog offers none and sends only the note; the reveal says when
// the new code stops working, from the created invite's `expires`. The real API
// client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, success: vi.fn(), error: vi.fn(), warning: vi.fn() }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: mocks.success, error: mocks.error, warning: mocks.warning }),
}))

import { setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import SettingsView from '../../src/views/settings/SettingsView.vue'

const misaka: User = {
  id: '019f71aa-0000-7000-8000-000000000001',
  username: 'misaka',
  email: 'misaka@example.test',
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [],
  default_workspace_id: null,
}

// A week from now, as the server's default INVITE_TTL_DAYS makes it.
const inAWeek = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000 + 60 * 1000).toISOString()
const created = {
  code: 'WI-ABCD-EFGH',
  note: 'for mum',
  status: 'unused',
  created: new Date().toISOString(),
  expires: inAWeek,
  redeemed_as: null,
  redeemed_at: null,
  revoked_at: null,
}

function toRequest([input, init]: unknown[]): Request {
  const url = input instanceof Request ? input.url : String(input)
  return new Request(new URL(url, 'https://family.example.test'), init as RequestInit)
}

function inviteCreates(): Request[] {
  return mocks.fetcher.mock.calls
    .map(toRequest)
    .filter((request) => request.method === 'POST' && request.url.endsWith('/api/invites'))
}

function dialog(): HTMLElement {
  const found = document.body.querySelector<HTMLElement>('dialog[open], [role="dialog"]')
  if (!found) throw new Error('no dialog is open')
  return found
}

function button(pattern: RegExp, scope: ParentNode = document.body): HTMLButtonElement {
  const found = [...scope.querySelectorAll('button')].find((candidate) =>
    pattern.test(candidate.textContent?.trim() ?? ''),
  )
  if (!found) throw new Error(`no ${pattern} button`)
  return found
}

describe('Settings invite generation', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const request = toRequest([input, init])
      if (request.method === 'POST' && request.url.endsWith('/api/invites')) {
        return Response.json(created)
      }
      return Response.json([])
    })
    setActivePinia(createPinia())
    useAuthStore().applyUser(misaka)
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('offers no lifetime, sends only the note and says when the code stops working', async () => {
    wrapper = mount(SettingsView, { attachTo: document.body })
    await flushPromises()

    button(/^(Generate|New) invite/).click()
    await flushPromises()
    expect(dialog().textContent).not.toContain('Expires in')
    const note = dialog().querySelector<HTMLInputElement>('input, textarea')
    if (!note) throw new Error('no note field in the invite dialog')
    note.value = 'for mum'
    note.dispatchEvent(new Event('input'))
    await flushPromises()
    button(/^Generate/, dialog()).click()
    await flushPromises()

    const [sent, ...more] = inviteCreates()
    expect(more).toEqual([])
    expect(await sent?.json()).toEqual({ note: 'for mum' })
    expect(document.body.textContent).toContain('WI-ABCD-EFGH')
    expect(document.body.textContent).toContain('expires in 7 days')
  })
})
