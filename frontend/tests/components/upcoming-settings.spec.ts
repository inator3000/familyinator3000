import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse, type User } from '../../src/api/client'
import UpcomingSettingsCard from '../../src/components/UpcomingSettingsCard.vue'
import { useAuthStore } from '../../src/stores/auth'

const WORKSPACE = '019f71aa-0000-7000-8000-0000000000w1'
const user = (role: string) =>
  ({
    id: '019f71aa-0000-7000-8000-000000000001',
    username: 'misaka',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role }],
    default_workspace_id: WORKSPACE,
  }) as unknown as User

// The archive's switches as the server keeps them.
let settings: {
  dead_ages: boolean
  inexact_dates: boolean
  birthdays: boolean
  wedding_anniversaries: boolean
  death_anniversaries: boolean
}
const DEFAULTS = {
  dead_ages: true,
  inexact_dates: false,
  birthdays: true,
  wedding_anniversaries: true,
  death_anniversaries: true,
}

function sent(): Request[] {
  return mocks.fetcher.mock.calls.map(
    ([input, init]) =>
      new Request(
        new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
        init,
      ),
  )
}
const changes = () => sent().filter((request) => request.method !== 'GET')

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const request = new Request(
    new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
    init,
  )
  if (new URL(request.url).pathname !== '/api/upcoming-settings')
    return Response.json({ detail: 'not here' }, { status: 404 })
  if (request.method === 'PATCH') settings = { ...settings, ...(await request.json()) }
  return Response.json(settings)
}

const switchOf = (label: string) => {
  const control = [
    ...document.body.querySelectorAll<HTMLElement>('dialog[open] [role="switch"]'),
  ].find((item) =>
    item
      .closest('.ik-toggle-field')!
      .querySelector('.ik-toggle-field__label')
      ?.textContent?.includes(label),
  )!
  return {
    control,
    on: control.getAttribute('aria-checked') === 'true',
    text: control.closest('.ik-toggle-field')!.textContent ?? '',
    disabled: (control as HTMLInputElement).disabled,
  }
}

// Misaka 19816: «would be N» for all «(+ мб налаштування)»; approximate and month-only
// dates «через налаштування».
describe('Settings → Upcoming dates', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    settings = { ...DEFAULTS }
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function mountCard(role = 'owner') {
    useAuthStore().applyUser(user(role))
    wrapper = mount(UpcomingSettingsCard, { attachTo: document.body })
    await flushPromises()
  }
  const button = (name: string) =>
    [...document.body.querySelectorAll<HTMLElement>('button')].find((item) =>
      item.textContent?.includes(name),
    )
  async function openPopup(role = 'owner') {
    await mountCard(role)
    button(role === 'viewer' ? 'Show upcoming dates' : 'Edit upcoming dates')!.click()
    await flushPromises()
  }

  // Misaka 20820: «Upcoming dates settings - move to попап».
  it('keeps the switches in a popup: the card has the button and how many are on', async () => {
    await mountCard()
    expect(document.body.querySelectorAll('dialog[open] [role="switch"]')).toHaveLength(0)
    expect(document.body.textContent).toContain('4 of 5 options on')

    button('Edit upcoming dates')!.click()
    await flushPromises()
    switchOf('Approximate and month-only dates').control.click()
    await flushPromises()
    expect(document.body.textContent).toContain('5 of 5 options on')
  })

  it('starts with the ages of the dead on and only exact days, each note by its state', async () => {
    await openPopup()
    const ages = switchOf('Ages of the dead')
    expect(ages.on).toBe(true)
    expect(ages.text).toContain('On: a dead person’s birthday says how old they would be')
    const inexact = switchOf('Approximate and month-only dates')
    expect(inexact.on).toBe(false)
    expect(inexact.text).toContain('Off: only exact days count.')
  })

  it('sets one switch for the archive at a time, the note following it', async () => {
    await openPopup()
    switchOf('Approximate and month-only dates').control.click()
    await flushPromises()
    expect(changes()).toHaveLength(1)
    expect(await changes()[0]!.json()).toEqual({ inexact_dates: true })
    const inexact = switchOf('Approximate and month-only dates')
    expect(inexact.on).toBe(true)
    expect(inexact.text).toContain('On: an approximate day counts like an exact one')

    switchOf('Ages of the dead').control.click()
    await flushPromises()
    expect(await changes()[1]!.json()).toEqual({ dead_ages: false })
    expect(switchOf('Ages of the dead').text).toContain('Off: a dead person’s birthday shows')
  })

  // Misaka 20820: «можливість вимкнути народження/весілля/смерті».
  it('has a switch for each kind of date, all on, each note by its state', async () => {
    await openPopup()
    for (const label of ['Birthdays', 'Wedding anniversaries', 'Death anniversaries']) {
      expect(switchOf(label).on).toBe(true)
      expect(switchOf(label).text).toContain('On: ')
    }
    switchOf('Wedding anniversaries').control.click()
    await flushPromises()
    expect(await changes()[0]!.json()).toEqual({ wedding_anniversaries: false })
    expect(switchOf('Wedding anniversaries').text).toContain('Off: no wedding anniversaries show.')
    expect(document.body.textContent).toContain('3 of 5 options on')
  })

  it('holds «Ages of the dead» while Birthdays are off', async () => {
    await openPopup()
    expect(switchOf('Ages of the dead').disabled).toBe(false)
    switchOf('Birthdays').control.click()
    await flushPromises()
    expect(switchOf('Ages of the dead').disabled).toBe(true)
    expect(switchOf('Birthdays').text).toContain('«Ages of the dead» has nothing to change')
    switchOf('Ages of the dead').control.click()
    await flushPromises()
    expect(changes()).toHaveLength(1)

    switchOf('Birthdays').control.click()
    await flushPromises()
    expect(switchOf('Ages of the dead').disabled).toBe(false)
  })

  it('shows a viewer the archive’s switches without letting them change', async () => {
    settings = { ...DEFAULTS, dead_ages: false, inexact_dates: true }
    await openPopup('viewer')
    expect(document.body.textContent).toContain('Only owners and editors can change them.')
    for (const label of ['Ages of the dead', 'Approximate and month-only dates'])
      expect(switchOf(label).disabled).toBe(true)
    expect(switchOf('Ages of the dead').on).toBe(false)
    switchOf('Ages of the dead').control.click()
    await flushPromises()
    expect(changes()).toEqual([])
  })
})
