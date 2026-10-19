import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced, so the
// test sees the request the app's own transport sends.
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

const created = {
  id: '019f71aa-0000-7000-8000-0000000000aa',
  name: 'home assistant',
  prefix: 'family_',
  last4: 'abcd',
  created: '2026-10-02T19:00:00Z',
  last_used: null,
  expires: '2026-12-31T19:00:00Z',
  status: 'active',
  plaintext: 'family_plaintext-token-abcd',
}

function toRequest([input, init]: unknown[]): Request {
  const url = input instanceof Request ? input.url : String(input)
  return new Request(new URL(url, 'https://family.example.test'), init as RequestInit)
}

function tokenCreates(): Request[] {
  return mocks.fetcher.mock.calls
    .map(toRequest)
    .filter((request) => request.method === 'POST' && request.url.endsWith('/api/tokens'))
}

function dialog(): HTMLElement {
  const found = document.body.querySelector<HTMLElement>('[role="dialog"]')
  if (!found) throw new Error('no dialog is open')
  return found
}

function button(label: string, scope: ParentNode = document.body): HTMLButtonElement {
  const found = [...scope.querySelectorAll('button')].find(
    (candidate) => candidate.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

async function fill(field: HTMLInputElement | null | undefined, value: string) {
  if (!field) throw new Error('no such field in the token dialog')
  field.value = value
  field.dispatchEvent(new Event('input'))
  await flushPromises()
}

function passwordField(): HTMLInputElement | null {
  return dialog().querySelector<HTMLInputElement>('input[type="password"]')
}

async function openTokenDialog() {
  button('Create token').click()
  await flushPromises()
  await fill(
    dialog().querySelector<HTMLInputElement>('input:not([type="password"])'),
    'home assistant',
  )
}

describe('Settings API token creation', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const request = toRequest([input, init])
      if (request.method === 'POST' && request.url.endsWith('/api/tokens')) {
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

  it('asks for the current password and sends nothing without it', async () => {
    wrapper = mount(SettingsView, { attachTo: document.body })
    await flushPromises()

    await openTokenDialog()

    const field = passwordField()
    expect(field?.name).toBe('current-password')
    expect(field?.autocomplete).toBe('current-password')
    expect(button('Create token', dialog()).disabled).toBe(true)
    button('Create token', dialog()).click()
    await flushPromises()
    expect(tokenCreates()).toEqual([])
  })

  it('sends the typed password as currentPassword', async () => {
    wrapper = mount(SettingsView, { attachTo: document.body })
    await flushPromises()

    await openTokenDialog()
    await fill(passwordField(), 'my-current-password')
    button('Create token', dialog()).click()
    await flushPromises()

    const [sent, ...more] = tokenCreates()
    expect(more).toEqual([])
    expect(sent?.headers.get('authorization')).toBe('Bearer this-tab-access-token')
    expect(await sent?.json()).toEqual({
      name: 'home assistant',
      expiresIn: '90d',
      currentPassword: 'my-current-password',
    })
    expect(document.body.textContent).toContain(created.plaintext)
  })
})
