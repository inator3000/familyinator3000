// The password change offers to end every API token too (audit A-P2-1): a token
// minted with a stolen password must die with the password when the user asks.
// Ticking the option has to reach the backend as revoke_api_tokens: true.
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
import { Toaster, clearToasts } from '@inator/ui-kit/v2'
let toaster: ReturnType<typeof mount> | null = null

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

function endpoint(input: unknown): string {
  const url = input instanceof Request ? input.url : String(input)
  return url.replace(/^.*\/api/, '')
}

function passwordRequests(): Request[] {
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
    .filter((request) => endpoint(request.url) === '/auth/password')
}

function dialog(): HTMLElement | null {
  return (
    [...document.body.querySelectorAll<HTMLElement>('dialog[open]')].find(
      (element) => element.querySelector('h2')?.textContent?.trim() === 'Change password',
    ) ?? null
  )
}

function button(label: string, scope: ParentNode = document.body): HTMLButtonElement {
  const found = [...scope.querySelectorAll('button')].find(
    (candidate) => candidate.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

function accountCard(): HTMLElement {
  const card = document.body.querySelector<HTMLElement>('section[aria-label="Account"]')
  if (!card) throw new Error('the page has no account card')
  return card
}

async function type(name: string, value: string) {
  const field = dialog()?.querySelector<HTMLInputElement>(`input[name="${name}"]`)
  if (!field) throw new Error(`the password dialog has no ${name} field`)
  field.value = value
  field.dispatchEvent(new Event('input'))
  await flushPromises()
}

describe('Settings password change ending API tokens', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    clearToasts()
    toaster = mount(Toaster, { attachTo: document.body })
    mocks.fetcher.mockReset()
    mocks.success.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      endpoint(input) === '/auth/password'
        ? new Response(null, { status: 204 })
        : Response.json([]),
    )
    setActivePinia(createPinia())
    useAuthStore().applyUser(misaka)
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    toaster?.unmount()
    toaster = null
    clearToasts()
    wrapper?.unmount()
    wrapper = null
  })

  it('sends revoke_api_tokens when the user ticks the option and says so', async () => {
    wrapper = mount(SettingsView, { attachTo: document.body })
    await flushPromises()

    button('Change password', accountCard()).click()
    await flushPromises()
    const option = dialog()?.querySelector<HTMLInputElement>('input[role="switch"]')
    if (!option) throw new Error('the password dialog offers no API token revocation')
    option.click()
    await flushPromises()
    await type('current-password', 'old-password')
    await type('new-password', 'new-password-1')
    await type('confirm-password', 'new-password-1')
    button('Change password', dialog() ?? undefined).click()
    await flushPromises()

    const [sent, ...more] = passwordRequests()
    expect(more).toEqual([])
    expect(await sent?.json()).toEqual({
      current_password: 'old-password',
      new_password: 'new-password-1',
      revoke_api_tokens: true,
    })
    expect(document.body.textContent).toContain(
      'Password changed. Other devices were signed out and API tokens revoked.',
    )
  })
})
