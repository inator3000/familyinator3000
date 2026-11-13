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

let passwordReply: () => Response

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

async function changePassword(current: string, next: string, confirm = next) {
  button('Change password', accountCard()).click()
  await flushPromises()
  if (!dialog()) throw new Error('Change password did not open a dialog')
  await type('current-password', current)
  await type('new-password', next)
  await type('confirm-password', confirm)
  button('Change password', dialog() ?? undefined).click()
  await flushPromises()
}

describe('Settings password change', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    clearToasts()
    toaster = mount(Toaster, { attachTo: document.body })
    mocks.fetcher.mockReset()
    mocks.success.mockReset()
    passwordReply = () => new Response(null, { status: 204 })
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      endpoint(input) === '/auth/password' ? passwordReply() : Response.json([]),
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

  it('changes the password from the account card through the app’s API client', async () => {
    wrapper = mount(SettingsView, { attachTo: document.body })
    await flushPromises()

    expect(document.body.querySelector('dialog[open] input[type="password"]')).toBeNull()
    await changePassword('old-password', 'new-password-1')

    const [sent, ...more] = passwordRequests()
    expect(more).toEqual([])
    expect(sent?.method).toBe('POST')
    expect(new URL(sent!.url).pathname).toBe('/api/auth/password')
    expect(sent?.headers.get('authorization')).toBe('Bearer this-tab-access-token')
    expect(await sent?.json()).toEqual({
      current_password: 'old-password',
      new_password: 'new-password-1',
    })
    await vi.waitFor(() => expect(dialog()).toBeNull())
    expect(document.body.textContent).toContain('Password changed. Other devices were signed out.')
  })

  it('shows the server refusal in the dialog and keeps what was typed', async () => {
    passwordReply = () =>
      Response.json(
        {
          detail: {
            code: 'current_password_invalid',
            message: 'The current password is incorrect',
          },
        },
        { status: 400 },
      )
    wrapper = mount(SettingsView, { attachTo: document.body })
    await flushPromises()

    await changePassword('wrong-password', 'new-password-1')

    expect(passwordRequests()).toHaveLength(1)
    expect(dialog()?.textContent).toContain('The current password is incorrect')
    expect(dialog()?.querySelector<HTMLInputElement>('input[name="current-password"]')?.value).toBe(
      'wrong-password',
    )
    expect(document.body.textContent).not.toContain(
      'Password changed. Other devices were signed out.',
    )
  })
})
