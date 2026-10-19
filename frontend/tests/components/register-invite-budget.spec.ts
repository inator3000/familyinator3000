import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

// Backend kit >= 0.14 refuses every registration with an invite, valid codes
// included, once 25 wrong codes were tried in 15 minutes (429). An invitee who
// hits that must not be told that their code is dead: they would ask for a new
// one, and it would fail the same way until the window moves on.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, success: vi.fn(), error: vi.fn(), warning: vi.fn() }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: mocks.success, error: mocks.error, warning: mocks.warning }),
}))

import RegisterView from '../../src/views/auth/RegisterView.vue'

const DEAD_INVITE = "That invite code doesn't exist or has been used already."

let registerReply: () => Response
let wrapper: ReturnType<typeof mount> | undefined

function endpoint(input: unknown): string {
  const url = input instanceof Request ? input.url : String(input)
  return url.replace(/^.*\/api/, '')
}

async function submitRegistration(): Promise<void> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div />' } },
      { path: '/login', component: { template: '<div />' } },
      { path: '/register', component: RegisterView },
    ],
  })
  await router.push('/register?invite=WI-7HX9-AS3K-M2QD')
  wrapper = mount(
    { template: '<router-view />' },
    {
      attachTo: document.body,
      global: { plugins: [router] },
    },
  )
  await flushPromises()

  for (const [selector, value] of [
    ['input[autocomplete="username"]', 'invitee'],
    ['input[autocomplete="new-password"]', 'a-long-enough-password'],
  ] as const) {
    const input = document.body.querySelector<HTMLInputElement>(selector)
    if (!input) throw new Error(`no ${selector}`)
    input.value = value
    input.dispatchEvent(new Event('input'))
  }
  await flushPromises()
  const form = document.body.querySelector('form')
  if (!form) throw new Error('the page has no form')
  form.dispatchEvent(new Event('submit', { cancelable: true }))
  await flushPromises()
}

describe('registration refused by the shared invite budget', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      endpoint(input) === '/auth/register' ? registerReply() : Response.json({}, { status: 401 }),
    )
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    document.body.innerHTML = ''
  })

  it('says to try again later instead of calling a valid code dead', async () => {
    registerReply = () =>
      Response.json(
        {
          detail: {
            code: 'invite_failures_exhausted',
            message: 'Too many invalid invite codes. Try again later.',
          },
        },
        { status: 429, headers: { 'Retry-After': '900' } },
      )

    await submitRegistration()

    expect(mocks.fetcher.mock.calls.some(([input]) => endpoint(input) === '/auth/register')).toBe(
      true,
    )
    expect(document.body.textContent).not.toContain(DEAD_INVITE)
    // The kit's text for every 429 with a code, timed from Retry-After (900 s).
    expect(document.body.textContent).toContain('Too many attempts. Try again in 15 minutes.')
  })

  it('still marks the invite field when the code is refused', async () => {
    registerReply = () =>
      Response.json(
        { detail: { code: 'invite_code_invalid', message: 'Invalid or unavailable invite code' } },
        { status: 400 },
      )

    await submitRegistration()

    expect(document.body.textContent).toContain(DEAD_INVITE)
  })
})
