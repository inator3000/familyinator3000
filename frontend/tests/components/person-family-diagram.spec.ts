import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The family editor inside says what it did in a message (the app's provider).
vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import PersonView from '../../src/views/people/PersonView.vue'
import { failOnce, tryAgain } from '../support/loadRetry'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { personRecord } from '../support/proofFixtures'

let record: Person
let newerOnTop: boolean
let familySides = true
let wrapper: ReturnType<typeof mount> | null = null

function respond(input: unknown): Response {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/tree')
    return Response.json({ ...mykolaTree, mode: 'family', total: mykolaTree.people.length })
  if (url.pathname === '/api/me/tree-settings')
    return Response.json({ mode: 'all', newer_on_top: newerOnTop, family_sides: familySides })
  if (url.pathname === '/api/me/home-person') return Response.json({ person: null })
  if (url.pathname === `/api/people/${record.id}`) return Response.json(record)
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const treeRequests = () =>
  mocks.fetcher.mock.calls
    .map(([input]) => new URL(String(input instanceof Request ? input.url : input), 'https://x'))
    .filter((url) => url.pathname === '/api/tree')

const miniNode = (given: string) =>
  [...document.body.querySelectorAll<HTMLElement>('.person-mini button.fam-node')].find((node) =>
    node.getAttribute('aria-label')?.startsWith(given),
  )!
const topOf = (given: string) => Number.parseFloat(miniNode(given).style.top)
const stripeOf = (given: string) =>
  miniNode(given).querySelector<HTMLElement>('.fam-node__stripe')?.style.background ?? null

async function open() {
  record = personRecord({ id: mykolaTree.focus_id })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/people/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(`/people/${record.id}`)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

beforeEach(() => {
  document.body.innerHTML = ''
  // The phone's Family / Tree choice is remembered on the device: every case starts on Family.
  localStorage.clear()
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => respond(input))
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('the family diagram on a person’s page', () => {
  it('asks for the family card’s own window, whatever the tree view shows', async () => {
    newerOnTop = true
    await open()
    const [request, ...rest] = treeRequests()
    expect(rest).toEqual([])
    expect(Object.fromEntries(request!.searchParams)).toEqual({
      focus: mykolaTree.focus_id,
      up: '1',
      down: '1',
      mode: 'family',
    })
  })

  it('opens a relative in a new tab on Cmd/Ctrl+click or a middle click, as a link would', async () => {
    newerOnTop = true
    const open_ = vi.spyOn(window, 'open').mockReturnValue(null)
    await open()
    const id = mykolaTree.people.find((person) => person.given === 'Kateryna')!.id
    const card = miniNode('Kateryna')
    card.dispatchEvent(
      new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true, metaKey: true }),
    )
    card.dispatchEvent(new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }))
    await flushPromises()
    expect(open_.mock.calls).toEqual([
      [`/people/${id}`, '_blank', 'noopener'],
      [`/people/${id}`, '_blank', 'noopener'],
    ])
    // The page stays on its person.
    expect(document.body.querySelector('.person-mini')).not.toBeNull()
    open_.mockRestore()
  })

  it('is drawn the way up the member’s tree is', async () => {
    newerOnTop = true
    await open()
    expect(topOf('Petro Mykolaiovych')).toBeLessThan(topOf('Mykola'))
    expect(topOf('Kateryna')).toBeGreaterThan(topOf('Mykola'))
    wrapper?.unmount()
    document.body.innerHTML = ''
    setActivePinia(createPinia())
    newerOnTop = false
    await open()
    expect(topOf('Kateryna')).toBeLessThan(topOf('Mykola'))
  })

  it('marks the family sides from the person, unless the member turned them off', async () => {
    newerOnTop = true
    familySides = true
    await open()
    expect(stripeOf('Petro Hryhorovych')).toBe('var(--fam-side-paternal)')
    expect(stripeOf('Kateryna')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Lidiia')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Mykola')).toBeNull()
    wrapper?.unmount()
    document.body.innerHTML = ''
    setActivePinia(createPinia())
    familySides = false
    await open()
    expect(document.body.querySelectorAll('.person-mini .fam-node__stripe')).toHaveLength(0)
    familySides = true
  })
})

describe('the family diagram on a phone (up to 600 px)', () => {
  beforeEach(() => {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: /max-width/.test(query),
      media: query,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('asks for two generations up and one down, and shows only parents, grandparents and children', async () => {
    newerOnTop = true
    await open()
    const [request] = treeRequests()
    expect(Object.fromEntries(request!.searchParams)).toEqual({
      focus: mykolaTree.focus_id,
      up: '2',
      down: '1',
      mode: 'direct',
    })
    const cards = [...document.body.querySelectorAll<HTMLElement>('.person-mini .fam-phone-card')]
    expect(cards.map((card) => card.querySelector('.fam-phone-card__given')!.textContent)).toEqual([
      'Hryhorii',
      'Paraskeviia',
      'Fedir',
      'Mariia',
      'Petro',
      'Kateryna',
      'Mykola',
      'Petro',
      'Olha',
      'Ivan',
    ])
    // No scaled tree, and no partner (Hanna) or half-sibling.
    expect(document.body.querySelector('.person-mini .fam-tree')).toBeNull()
    expect(document.body.querySelector('.person-mini')!.textContent).not.toContain('Hanna')
  })

  // Misaka 19511: «поверни можливість включити tree на person page».
  it('switches to the family’s mini tree, partners and siblings too, and keeps it after a reload', async () => {
    newerOnTop = true
    await open()
    const picked = () =>
      document.body
        .querySelector('.person-mini [role="radiogroup"] [aria-checked="true"]')
        ?.textContent?.trim()
    const pick = async (label: string) => {
      ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini [role="radio"]')]
        .find((button) => button.textContent?.trim() === label)!
        .click()
      await flushPromises()
    }
    expect(picked()).toBe('Family')
    expect(document.body.querySelector('.person-mini .fam-tree')).toBeNull()

    await pick('Tree')
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()
    expect(document.body.querySelector('.person-mini .fam-phone-card')).toBeNull()
    expect(miniNode('Hanna')).toBeDefined()
    expect(Object.fromEntries(treeRequests().at(-1)!.searchParams)).toMatchObject({
      focus: mykolaTree.focus_id,
      mode: 'family',
    })

    // A reload: the page asks for the tree's window straight away.
    wrapper!.unmount()
    mocks.fetcher.mockClear()
    await open()
    expect(picked()).toBe('Tree')
    expect(treeRequests()).toHaveLength(1)
    expect(treeRequests()[0]!.searchParams.get('mode')).toBe('family')
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()

    await pick('Family')
    expect(document.body.querySelector('.person-mini .fam-phone-card')).not.toBeNull()
    expect(document.body.querySelector('.person-mini .fam-tree')).toBeNull()
  })

  it('keeps drawing the shown view until the other window arrives', async () => {
    await open()
    let release: () => void = () => {}
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const answer = respond(input)
      if (new URL(String(input), 'https://x').pathname !== '/api/tree') return answer
      await new Promise<void>((resolve) => {
        release = resolve
      })
      return answer
    })
    ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini [role="radio"]')]
      .find((button) => button.textContent?.trim() === 'Tree')!
      .click()
    await flushPromises()
    // Waiting: the cards stay, and no tree is drawn from the cards' window.
    expect(document.body.querySelector('.person-mini .fam-tree')).toBeNull()
    expect(document.body.querySelector('.person-mini .fam-phone-card')).not.toBeNull()
    release()
    await flushPromises()
    expect(document.body.querySelector('.person-mini .fam-phone-card')).toBeNull()
    expect(miniNode('Hanna')).toBeDefined()
  })

  it('says so when the tree could not be loaded after the tap, and loads it from «Try again»', async () => {
    await open()
    failOnce(mocks.fetcher, '/tree')
    ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini [role="radio"]')]
      .find((button) => button.textContent?.trim() === 'Tree')!
      .click()
    await flushPromises()
    // The cards stay, under the failure, until the tree arrives.
    expect(document.body.querySelector('.person-mini .fam-phone-card')).not.toBeNull()
    await tryAgain()
    expect(document.body.querySelector('.person-mini .fam-phone-card')).toBeNull()
    expect(miniNode('Hanna')).toBeDefined()
  })

  it('drops the failure when Family is picked again, whether the ask failed before or after', async () => {
    const pick = async (label: string) => {
      ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini [role="radio"]')]
        .find((button) => button.textContent?.trim() === label)!
        .click()
      await flushPromises()
    }
    const alert = () => document.body.querySelector('.person-mini [role="alert"]')
    await open()
    // Failed first, then back to Family.
    failOnce(mocks.fetcher, '/tree')
    await pick('Tree')
    expect(alert()).not.toBeNull()
    await pick('Family')
    expect(alert()).toBeNull()
    expect(document.body.querySelector('.person-mini .fam-phone-card')).not.toBeNull()

    // Back to Family while the ask is out, and it fails after.
    const reply = mocks.fetcher.getMockImplementation()!
    let fail: () => void = () => {}
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      if (new URL(String(input), 'https://x').pathname !== '/api/tree') return reply(input, init)
      await new Promise<void>((_, reject) => {
        fail = () => reject(new TypeError('Failed to fetch'))
      })
      return reply(input, init)
    })
    await pick('Tree')
    await pick('Family')
    fail()
    await flushPromises()
    expect(alert()).toBeNull()
    expect(document.body.querySelector('.person-mini .fam-phone-card')).not.toBeNull()
  })

  // Misaka 19570: «мб family лінки теж відразу на профіль робити?»
  it('opens a relative’s page from their card; the page’s own card is no link', async () => {
    newerOnTop = true
    await open()
    const fedir = mykolaTree.people.find((person) => person.given === 'Fedir')!
    const card = [
      ...document.body.querySelectorAll<HTMLElement>('.person-mini .fam-phone-card'),
    ].find((link) => link.textContent?.includes('Fedir'))!
    expect(card.tagName).toBe('A')
    expect(card.getAttribute('href')).toBe(`/people/${fedir.id}`)
    expect(card.getAttribute('aria-label')).not.toMatch(/tree/i)
    const self = document.body.querySelector<HTMLElement>(
      '.person-mini .fam-phone-card[aria-current="true"]',
    )!
    expect(self.textContent).toContain('Mykola')
    expect(self.tagName).not.toBe('A')
    expect(self.closest('a')).toBeNull()
  })

  it('keeps the full tree one tap away, centred on the page’s person, in Family and in Tree', async () => {
    await open()
    const expand = () =>
      document.body.querySelector<HTMLAnchorElement>('.person-mini a[aria-label="Open in tree"]')
    expect(expand()?.getAttribute('href')).toBe(`/tree?focus=${mykolaTree.focus_id}`)
    ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini [role="radio"]')]
      .find((button) => button.textContent?.trim() === 'Tree')!
      .click()
    await flushPromises()
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()
    expect(expand()?.getAttribute('href')).toBe(`/tree?focus=${mykolaTree.focus_id}`)
  })
})

describe('the family diagram across the phone breakpoint', () => {
  let phone = false
  const listeners = new Set<(event: { matches: boolean }) => void>()
  beforeEach(() => {
    phone = false
    listeners.clear()
    vi.stubGlobal('matchMedia', (query: string) => ({
      get matches() {
        return /max-width/.test(query) ? phone : false
      },
      media: query,
      addEventListener: (_: string, listener: (event: { matches: boolean }) => void) =>
        /max-width/.test(query) && listeners.add(listener),
      removeEventListener: (_: string, listener: (event: { matches: boolean }) => void) =>
        listeners.delete(listener),
      addListener() {},
      removeListener() {},
    }))
  })
  afterEach(() => vi.unstubAllGlobals())
  const turn = async (next: boolean) => {
    phone = next
    for (const listener of listeners) listener({ matches: next })
    await flushPromises()
  }
  const modes = () => treeRequests().map((url) => url.searchParams.get('mode'))
  const phoneCards = () => document.body.querySelectorAll('.person-mini .fam-phone-card').length
  const scaled = () => document.body.querySelector('.person-mini .fam-tree')

  it('asks for the other window when the width crosses 600 px, either way', async () => {
    newerOnTop = true
    await open()
    expect(modes()).toEqual(['family'])
    expect(scaled()).not.toBeNull()
    await turn(true)
    expect(modes()).toEqual(['family', 'direct'])
    expect(phoneCards()).toBe(10)
    await turn(false)
    expect(modes()).toEqual(['family', 'direct', 'family'])
    expect(scaled()).not.toBeNull()
    expect(phoneCards()).toBe(0)
  })

  it.each(['person', 'tree'] as const)(
    'asks again when the width crosses while the page is loading (the %s answer held)',
    async (held) => {
      newerOnTop = true
      let release: () => void = () => {}
      const gate = new Promise<void>((resolve) => (release = resolve))
      mocks.fetcher.mockImplementation(async (input: unknown) => {
        const url = new URL(String(input instanceof Request ? input.url : input), 'https://x')
        const first = held === 'tree' ? url.pathname === '/api/tree' && modes().length === 1 : true
        if (
          first &&
          url.pathname === (held === 'person' ? `/api/people/${record.id}` : '/api/tree')
        )
          await gate
        return respond(input)
      })
      await open()
      await turn(true)
      release()
      await flushPromises()
      expect(modes()).toEqual(['family', 'direct'])
      expect(phoneCards()).toBe(10)
    },
  )
})

describe('the family diagram when the page moves to another person', () => {
  let phone = false
  const listeners = new Set<(event: { matches: boolean }) => void>()
  const A = mykolaTree.focus_id
  const of = (given: string) => mykolaTree.people.find((person) => person.given === given)!
  const B = of('Kateryna').id
  const C = of('Hanna').id
  /** Answers held until released, by request ("tree:<focus>:<mode>", "person:<id>"). */
  let held: Map<string, { gate: Promise<void>; release: () => void }>
  const hold = (key: string) => {
    let release: () => void = () => {}
    const gate = new Promise<void>((resolve) => (release = resolve))
    held.set(key, { gate, release })
  }
  let failing: string | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    phone = false
    listeners.clear()
    held = new Map()
    failing = null
    newerOnTop = true
    vi.stubGlobal('matchMedia', (query: string) => ({
      get matches() {
        return /max-width/.test(query) ? phone : false
      },
      media: query,
      addEventListener: (_: string, listener: (event: { matches: boolean }) => void) =>
        /max-width/.test(query) && listeners.add(listener),
      removeEventListener: (_: string, listener: (event: { matches: boolean }) => void) =>
        listeners.delete(listener),
      addListener() {},
      removeListener() {},
    }))
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x')
      const focus = url.searchParams.get('focus')
      const personId = url.pathname.startsWith('/api/people/')
        ? url.pathname.split('/').pop()!
        : null
      const key = focus
        ? `tree:${focus}:${url.searchParams.get('mode')}`
        : personId
          ? `person:${personId}`
          : ''
      const wait = held.get(key)
      if (wait) await wait.gate
      if (focus)
        return Response.json({
          ...mykolaTree,
          focus_id: focus,
          mode: 'family',
          total: mykolaTree.people.length,
        })
      if (personId) {
        if (failing === personId) return Response.json({ detail: 'down' }, { status: 500 })
        const given = mykolaTree.people.find((person) => person.id === personId)!.given!
        return Response.json(personRecord({ id: personId, display_name: `${given} Kovalenko` }))
      }
      return respond(input)
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  async function openAt(id: string) {
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/people/:id', component: PersonView },
        { path: '/:p(.*)*', component: { template: '<div />' } },
      ],
    })
    await router.push(`/people/${id}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }
  const turn = async (next: boolean) => {
    phone = next
    for (const listener of listeners) listener({ matches: next })
    await flushPromises()
  }
  const asked = () =>
    treeRequests().map((url) => {
      const focus = url.searchParams.get('focus')
      const who = focus === A ? 'A' : focus === B ? 'B' : focus === C ? 'C' : focus
      return `${who}:${url.searchParams.get('mode')}`
    })
  const heading = () => document.body.querySelector('h1')?.textContent?.trim()
  const diagram = () => document.body.querySelector('.person-mini')?.textContent ?? ''
  const self = () =>
    document.body.querySelector('.person-mini .fam-phone-card[aria-current="true"]')?.textContent

  it('keeps the diagram with the person it shows until the next person has loaded', async () => {
    await openAt(A)
    expect(heading()).toContain('Mykola')
    // B's family (her parents Fedir and Mariia) is outside A's family card.
    expect(diagram()).not.toContain('Fedir')
    hold(`person:${B}`)
    failing = B
    void router.push(`/people/${B}`)
    await flushPromises()
    // B's tree has answered, her person not yet: still A's page and A's diagram.
    expect(heading()).toContain('Mykola')
    expect(diagram()).not.toContain('Fedir')
    held.get(`person:${B}`)!.release()
    await flushPromises()
    // B could not be loaded: the page still shows A, and A's diagram with it.
    expect(diagram()).not.toContain('Fedir')
  })

  it('ends on the new person’s window when the width crosses while they load', async () => {
    await openAt(A)
    hold(`tree:${B}:family`)
    void router.push(`/people/${B}`)
    await flushPromises()
    await turn(true)
    held.get(`tree:${B}:family`)!.release()
    await flushPromises()
    // A is still shown when the width crosses, so A is asked again; B's own phone window follows.
    expect(asked()).toEqual(['A:family', 'B:family', 'A:direct', 'B:direct'])
    expect(self()).toContain('Kateryna')
  })

  it('lets a superseded answer change nothing when the width crosses after it', async () => {
    await openAt(A)
    hold(`tree:${C}:family`)
    hold(`tree:${B}:family`)
    void router.push(`/people/${C}`)
    await flushPromises()
    void router.push(`/people/${B}`)
    await flushPromises()
    // C's answer comes back after B was asked for: the page drops it, and B is still out.
    held.get(`tree:${C}:family`)!.release()
    await flushPromises()
    await turn(true)
    held.get(`tree:${B}:family`)!.release()
    await flushPromises()
    expect(asked()).toEqual(['A:family', 'C:family', 'B:family', 'A:direct', 'B:direct'])
    expect(self()).toContain('Kateryna')
  })

  it('drops a re-ask for the person the page has left', async () => {
    await openAt(A)
    hold(`person:${B}`)
    hold(`tree:${A}:direct`)
    void router.push(`/people/${B}`)
    await flushPromises()
    // B's tree is in, her person not: the page still shows A, so a crossing re-asks for A.
    await turn(true)
    await turn(false)
    held.get(`person:${B}`)!.release()
    await flushPromises()
    held.get(`tree:${A}:direct`)!.release()
    await flushPromises()
    expect(heading()).toContain('Kateryna')
    expect(diagram()).toContain('Fedir')
    expect(asked()).toEqual(['A:family', 'B:family', 'A:direct'])
  })

  it('drops a re-ask for the person the page has left, on the phone too', async () => {
    await openAt(A)
    hold(`person:${B}`)
    hold(`tree:${A}:direct`)
    void router.push(`/people/${B}`)
    await flushPromises()
    await turn(true)
    held.get(`person:${B}`)!.release()
    await flushPromises()
    // B is shown and asked again at the phone width; A's late answer must not replace her.
    held.get(`tree:${A}:direct`)!.release()
    await flushPromises()
    expect(asked()).toEqual(['A:family', 'B:family', 'A:direct', 'B:direct'])
    expect(heading()).toContain('Kateryna')
    expect(self()).toContain('Kateryna')
  })

  it('drops a re-ask still out when the page has moved on at the same width', async () => {
    await openAt(A)
    hold(`tree:${A}:direct`)
    await turn(true)
    // B is asked for and shown at the phone width while A's re-ask is still out.
    await router.push(`/people/${B}`)
    await flushPromises()
    held.get(`tree:${A}:direct`)!.release()
    await flushPromises()
    expect(asked()).toEqual(['A:family', 'A:direct', 'B:direct'])
    expect(self()).toContain('Kateryna')
  })

  it('drops a re-ask whose answer comes after the width crossed back', async () => {
    await openAt(A)
    hold(`tree:${A}:direct`)
    await turn(true)
    await turn(false)
    held.get(`tree:${A}:direct`)!.release()
    await flushPromises()
    // Still the family card's window: no grandparents (Hryhorii) on the desktop diagram.
    expect(diagram()).not.toContain('Hryhorii')
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()
    expect(asked()).toEqual(['A:family', 'A:direct'])
  })

  it('matches the width after a navigation that failed', async () => {
    await openAt(A)
    hold(`tree:${B}:family`)
    failing = B
    void router.push(`/people/${B}`)
    await flushPromises()
    await turn(true)
    held.get(`tree:${B}:family`)!.release()
    await flushPromises()
    // B could not be loaded: A stays, now in the phone's window.
    expect(asked()).toEqual(['A:family', 'B:family', 'A:direct'])
    expect(self()).toContain('Mykola')
    expect(document.body.querySelectorAll('.person-mini .fam-phone-card')).toHaveLength(10)
  })
})
