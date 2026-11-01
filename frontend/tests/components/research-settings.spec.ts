import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { ModalCard, PageCard } from '@inator/ui-kit'
import { setTokensFromResponse, type User } from '../../src/api/client'
import ResearchSettingsCard from '../../src/components/ResearchSettingsCard.vue'
import { useArchiveImportStore } from '../../src/stores/archiveImport'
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
let importing = false
let failing = false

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
  if (new URL(request.url).pathname === '/api/imports/active')
    return Response.json({ active: importing, job: 'import', import_id: 'j1', done: 1, total: 2 })
  if (new URL(request.url).pathname !== '/api/research-settings')
    return Response.json({ detail: 'not here' }, { status: 404 })
  if (failing && request.method === 'GET')
    return Response.json({ detail: 'Cannot read now' }, { status: 409 })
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
    importing = false
    failing = false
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
  const button = (name: string) =>
    [...document.body.querySelectorAll<HTMLElement>('button')].find((item) =>
      item.textContent?.includes(name),
    )
  async function openPopup(role = 'owner') {
    await mountCard(role)
    button(role === 'viewer' ? 'Show research suggestions' : 'Edit research suggestions')!.click()
    await flushPromises()
  }

  // Misaka 20820: «Research suggestions settings - move to попап».
  it('keeps the switches in a popup: the card has the button and how many are on', async () => {
    off = ['photo', 'names']
    await mountCard()
    expect(switches()).toEqual([])
    expect(document.body.textContent).toContain('7 of 9 checks on')

    button('Edit research suggestions')!.click()
    await flushPromises()
    expect(switches()).toHaveLength(9)

    switchOf('Sex').click()
    await flushPromises()
    expect(changes()).toHaveLength(1)
    expect(document.body.textContent).toContain('6 of 9 checks on')
  })

  it('shows the popup as the server has it now, not as Settings found it', async () => {
    await mountCard()
    off = ['photo']
    button('Edit research suggestions')!.click()
    await flushPromises()
    expect(switches().find((item) => item.text.includes('Photo'))!.on).toBe(false)
    expect(document.body.textContent).toContain('8 of 9 checks on')
  })

  it('lets a save outrun a read still on its way', async () => {
    await mountCard()
    let answer!: (value: Response) => void
    const late = new Promise<Response>((resolve) => (answer = resolve))
    mocks.fetcher.mockImplementationOnce(() => late)
    button('Edit research suggestions')!.click()
    await flushPromises()
    switchOf('Photo').click()
    await flushPromises()
    answer(Response.json({ off: [] }))
    await flushPromises()
    expect(switches().find((item) => item.text.includes('Photo'))!.on).toBe(false)
  })

  const popup = () => wrapper!.findComponent(ModalCard)

  it('closes by its Close button and by the kit’s own ways out', async () => {
    await openPopup()
    expect(popup().props('show')).toBe(true)
    button('Close')!.click()
    await flushPromises()
    expect(popup().props('show')).toBe(false)

    button('Edit research suggestions')!.click()
    await flushPromises()
    expect(popup().props('show')).toBe(true)
    popup().vm.$emit('update:show', false)
    await flushPromises()
    expect(popup().props('show')).toBe(false)
  })

  it('says a failed load on the card while closed, in the popup while open', async () => {
    failing = true
    await mountCard()
    const card = () => wrapper!.findComponent(PageCard)
    expect(card().text()).toContain('Cannot read now')
    expect(popup().props('show')).toBe(false)

    button('Edit research suggestions')!.click()
    await flushPromises()
    expect(card().text()).not.toContain('Cannot read now')
    expect(document.body.querySelector('.inator-modal-card')!.textContent).toContain(
      'Cannot read now',
    )

    failing = false
    button('Retry')!.click()
    await flushPromises()
    expect(switches()).toHaveLength(9)
  })

  // Rei r1 on #210: the popup can close while a save is on its way.
  function holdSaves() {
    let answer!: (value: Response) => void
    const held = new Promise<Response>((resolve) => (answer = resolve))
    const real = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) =>
      init?.method === 'PATCH' ? held : real(input, init),
    )
    return answer
  }

  it('says a refused save on the card when the popup was closed before it came', async () => {
    await openPopup()
    const answer = holdSaves()
    switchOf('Photo').click()
    await flushPromises()
    button('Close')!.click()
    await flushPromises()
    answer(Response.json({ detail: 'Try later' }, { status: 409 }))
    await flushPromises()
    expect(wrapper!.findComponent(PageCard).text()).toContain('Try later')
    expect(wrapper!.findComponent(PageCard).text()).toContain('9 of 9 checks on')

    // Seen there, it does not follow into the popup.
    button('Edit research suggestions')!.click()
    await flushPromises()
    expect(document.body.querySelector('.inator-modal-card')!.textContent).not.toContain(
      'Try later',
    )
  })

  it('does not let a read begun during a save answer after it', async () => {
    await openPopup()
    const answer = holdSaves()
    switchOf('Photo').click()
    await flushPromises()
    button('Close')!.click()
    await flushPromises()
    const reads = () => sent().filter((request) => request.method === 'GET').length
    const before = reads()
    button('Edit research suggestions')!.click()
    await flushPromises()
    expect(reads()).toBe(before)
    answer(Response.json({ off: ['photo'] }))
    await flushPromises()
    expect(document.body.textContent).toContain('8 of 9 checks on')
  })

  it('reads again after a refused save, for what the cancelled read would have brought', async () => {
    await openPopup()
    refuse = true
    off = ['names']
    switchOf('Photo').click()
    await flushPromises()
    const card = () => wrapper!.findComponent(PageCard).text()
    expect(document.body.querySelector('.inator-modal-card')!.textContent).toContain('Try later')
    expect(card()).not.toContain('Try later')
    expect(card()).toContain('8 of 9 checks on')

    // Read in the popup, it goes with it: nothing stays on the card to dismiss.
    button('Close')!.click()
    await flushPromises()
    expect(card()).not.toContain('Try later')
  })

  it('takes a refusal away with the popup by the kit’s own ways out too', async () => {
    await openPopup()
    refuse = true
    switchOf('Photo').click()
    await flushPromises()
    popup().vm.$emit('update:show', false)
    await flushPromises()
    expect(wrapper!.findComponent(PageCard).text()).not.toContain('Try later')
  })

  it('says it once when the save and the read after it fail alike, and Retry clears it', async () => {
    await openPopup()
    mocks.fetcher.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    switchOf('Photo').click()
    await flushPromises()
    const notices = () => document.body.querySelectorAll('.inator-modal-card .inator-inline-notice')
    expect(notices()).toHaveLength(1)

    mocks.fetcher.mockImplementation(reply)
    button('Retry')!.click()
    await flushPromises()
    expect(notices()).toHaveLength(0)
    expect(switches()).toHaveLength(9)
  })

  it('says it once on the card too when the popup closed during the save', async () => {
    await openPopup()
    let fail: (reason: Error) => void = () => {}
    mocks.fetcher.mockImplementation(
      () =>
        new Promise((_resolve, reject) => {
          fail = reject
        }),
    )
    switchOf('Photo').click()
    await flushPromises()
    button('Close')!.click()
    await flushPromises()
    mocks.fetcher.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    fail(new TypeError('Failed to fetch'))
    await flushPromises()
    const notices = () =>
      wrapper!.findComponent(PageCard).element.querySelectorAll('.inator-inline-notice')
    expect(notices()).toHaveLength(1)

    mocks.fetcher.mockImplementation(reply)
    button('Retry')!.click()
    await flushPromises()
    expect(notices()).toHaveLength(0)
  })

  it('keeps a refusal in view when the read after it fails too', async () => {
    await openPopup()
    refuse = true
    failing = true
    switchOf('Photo').click()
    await flushPromises()
    const popupText = document.body.querySelector('.inator-modal-card')!.textContent
    expect(popupText).toContain('Try later')
    expect(popupText).toContain('Cannot read now')

    failing = false
    button('Retry')!.click()
    await flushPromises()
    expect(document.body.querySelector('.inator-modal-card')!.textContent).not.toContain(
      'Try later',
    )
  })

  it('tells only someone who cannot change them that they cannot', async () => {
    await openPopup()
    expect(document.body.textContent).not.toContain('Only owners and editors')
  })

  // Misaka 20484: the archive is read-only while an import or undo runs; the popup still reads.
  it('says «Show» and changes nothing while an import runs', async () => {
    importing = true
    useAuthStore().applyUser(user('owner'))
    await useArchiveImportStore().refresh()
    await mountCard()
    expect(button('Edit research suggestions')).toBeUndefined()
    button('Show research suggestions')!.click()
    await flushPromises()
    expect(switches()).toHaveLength(9)
    expect(switches().every((item) => item.disabled)).toBe(true)
    switchOf('Sex').click()
    await flushPromises()
    expect(changes()).toEqual([])
  })

  it('has one switch per legend group, all on in a new archive, each note saying «On:»', async () => {
    await openPopup()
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
    await openPopup()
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
    await openPopup()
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
    await openPopup('editor')
    const names = switches().find((item) => item.text.includes('Names'))!
    expect(names.on).toBe(false)
    expect(names.text).toContain('Off: ')
  })

  it('keeps the switch as it was when the server refuses it', async () => {
    refuse = true
    await openPopup()
    switchOf('Sex').click()
    await flushPromises()
    expect(switches().find((item) => item.text.includes('Sex'))!.on).toBe(true)
    expect(document.body.textContent).toContain('Try later')

    // The next save that goes through takes the refusal away.
    refuse = false
    switchOf('Sex').click()
    await flushPromises()
    expect(switches().find((item) => item.text.includes('Sex'))!.on).toBe(false)
    expect(document.body.textContent).not.toContain('Try later')
  })

  it('lets a viewer read the switches and change none', async () => {
    off = ['photo']
    await openPopup('viewer')
    expect(document.body.textContent).toContain('Only owners and editors can change them.')
    expect(switches().every((item) => item.disabled)).toBe(true)
    expect(switches().find((item) => item.text.includes('Photo'))!.on).toBe(false)
    switchOf('Sex').click()
    await flushPromises()
    expect(changes()).toEqual([])
  })
})
