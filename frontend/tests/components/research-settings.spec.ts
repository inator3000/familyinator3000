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
import ResearchSettingsCard from '../../src/components/ResearchSettingsCard.vue'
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

// The server's switches: the groups that are off, in the legend's order.
const ORDER = [
  'parents',
  'birth',
  'death',
  'sources',
  'conflicts',
  'duplicates',
  'photo',
  'names',
  'sex',
]
let off: string[]
let refuse = false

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
  if (new URL(request.url).pathname !== '/api/research-settings')
    return Response.json({ detail: 'not here' }, { status: 404 })
  if (request.method === 'PATCH') {
    if (refuse) return Response.json({ detail: 'Try later' }, { status: 409 })
    const { group, on } = (await request.json()) as { group: string; on: boolean }
    off = ORDER.filter((item) => (item === group ? !on : off.includes(item)))
  }
  return Response.json({ off })
}

// Each switch: whether it is on, its label and note, whether it can be used.
const switches = () =>
  [...document.body.querySelectorAll<HTMLElement>('[role="switch"]')].map((control) => {
    const row = control.closest('.inator-toggle-field')!
    return {
      on: control.getAttribute('aria-checked') === 'true',
      text: row.textContent ?? '',
      disabled: control.classList.contains('n-switch--disabled'),
    }
  })
const switchOf = (label: string) =>
  [...document.body.querySelectorAll<HTMLElement>('[role="switch"]')].find((control) =>
    control.closest('.inator-toggle-field')!.textContent?.includes(label),
  )!

describe('Settings → Research suggestions', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    off = []
    refuse = false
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
    wrapper = mount(ResearchSettingsCard, { attachTo: document.body })
    await flushPromises()
  }

  it('has one switch per legend group, all on in a new archive, each note saying «On:»', async () => {
    await mountCard()
    const found = switches()
    expect(found).toHaveLength(9)
    expect(found.every((item) => item.on && !item.disabled)).toBe(true)
    for (const label of [
      'Missing parents',
      'Birth date',
      'Death date',
      'Sources',
      'Photo',
      'Names',
      'Sex',
    ])
      expect(found.some((item) => item.text.includes(label))).toBe(true)
    expect(found.every((item) => /On: /.test(item.text))).toBe(true)
  })

  it('turns a group off for the archive and back on, the note following the state', async () => {
    await mountCard()
    switchOf('Photo').click()
    await flushPromises()
    expect(changes()).toHaveLength(1)
    expect(await changes()[0].json()).toEqual({ group: 'photo', on: false })
    const photo = () => switches().find((item) => item.text.includes('Photo'))!
    expect(photo().on).toBe(false)
    expect(photo().text).toContain('Off: no photo suggestions.')
    // The others stay on.
    expect(switches().filter((item) => !item.on)).toHaveLength(1)

    switchOf('Photo').click()
    await flushPromises()
    expect(await changes()[1].json()).toEqual({ group: 'photo', on: true })
    expect(photo().on).toBe(true)
    expect(photo().text).toContain('On: ')
  })

  // Misaka 19853: «Death — Off: no one is asked for a death.» read as if the people in the tree
  // were asked to die; the notes say what the app suggests to the user.
  it('says what the app suggests, in both states, never that people are asked', async () => {
    await mountCard()
    const death = () => switches().find((item) => item.text.includes('Death date'))!
    expect(death().text).toContain(
      'On: suggests adding a death for people who have died with none recorded.',
    )
    switchOf('Death date').click()
    await flushPromises()
    expect(death().on).toBe(false)
    expect(death().text).toContain('Off: no death-date suggestions.')
    for (const item of switches()) expect(item.text).not.toMatch(/no one is|are asked|is asked/)
  })

  it('shows what the server has: a group another member turned off reads off', async () => {
    off = ['names']
    await mountCard('editor')
    const names = switches().find((item) => item.text.includes('Names'))!
    expect(names.on).toBe(false)
    expect(names.text).toContain('Off: ')
  })

  it('keeps the switch as it was when the server refuses it', async () => {
    refuse = true
    await mountCard()
    switchOf('Sex').click()
    await flushPromises()
    expect(switches().find((item) => item.text.includes('Sex'))!.on).toBe(true)
    expect(document.body.textContent).toContain('Try later')
  })

  it('lets a viewer read the switches and change none', async () => {
    off = ['photo']
    await mountCard('viewer')
    expect(document.body.textContent).toContain('Only owners and editors can change them.')
    expect(switches().every((item) => item.disabled)).toBe(true)
    expect(switches().find((item) => item.text.includes('Photo'))!.on).toBe(false)
    switchOf('Sex').click()
    await flushPromises()
    expect(changes()).toEqual([])
  })
})
