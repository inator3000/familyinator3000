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
import { device, expectNoTooltip, expectTooltip } from '../support/tooltips'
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

describe('the family diagram on a phone (390 px)', () => {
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

  // Misaka 19673: «мб просто зробити зону зі скролом для mini tree … Тоді не треба цей костиль з family».
  it('draws the family’s mini tree from the one window a computer asks for, with no Family / Tree switch', async () => {
    newerOnTop = true
    await open()
    expect(treeRequests().map((url) => Object.fromEntries(url.searchParams))).toEqual([
      { focus: mykolaTree.focus_id, up: '1', down: '1', mode: 'family' },
    ])
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()
    expect(document.body.querySelector('.person-mini [role="radiogroup"]')).toBeNull()
    // Partners and half-siblings too, as on a computer.
    expect(miniNode('Hanna')).toBeTruthy()
  })

  it('opens a relative’s page from their card; the page’s own card stays put', async () => {
    newerOnTop = true
    await open()
    const fedir = mykolaTree.people.find((person) => person.given === 'Kateryna')!
    const router = (wrapper!.vm as unknown as { $router: ReturnType<typeof createRouter> }).$router
    miniNode('Mykola').click()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(`/people/${mykolaTree.focus_id}`)
    miniNode('Kateryna').click()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(`/people/${fedir.id}`)
  })

  // Misaka 20859: a tap left the tooltip standing over the page.
  it('leaves no tooltip standing after a tap on Open in tree', async () => {
    device({ hover: false, narrow: true })
    await open()
    await expectNoTooltip(document.body.querySelector('.person-mini a[aria-label="Open in tree"]')!)
  })

  it('names Open in tree in a tooltip to a mouse in a narrow window', async () => {
    device({ hover: true, narrow: true })
    await open()
    await expectTooltip(
      document.body.querySelector('.person-mini a[aria-label="Open in tree"]')!,
      'Open in tree',
    )
  })

  it('keeps the full tree one tap away at the end of the summary line, centred on the page’s person', async () => {
    await open()
    const expand = document.body.querySelector('.person-mini a[aria-label="Open in tree"]')!
    expect(expand.getAttribute('href')).toBe(`/tree?focus=${mykolaTree.focus_id}`)
    // Under the diagram, on the summary's own line.
    const diagram = document.body.querySelector('.person-mini .fam-tree')!
    expect(diagram.compareDocumentPosition(expand) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const line = document.body.querySelector('.person-mini__foot')!.parentElement!.parentElement!
    expect(line.contains(expand)).toBe(true)
    expect(line.textContent).toContain('Parents unknown')
  })

  it('says so on the family card when the tree could not be loaded, and loads it from «Try again»', async () => {
    failOnce(mocks.fetcher, '/tree')
    await open()
    // The page itself stands; only the diagram is missing.
    expect(document.body.querySelector('h1')?.textContent).toContain('Mykola')
    expect(document.body.querySelector('.person-mini [role="alert"]')).not.toBeNull()
    expect(document.body.querySelector('.person-mini .fam-tree')).toBeNull()
    await tryAgain()
    expect(document.body.querySelector('.person-mini [role="alert"]')).toBeNull()
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()
  })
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
      if (focus && failing === `tree:${focus}`)
        return Response.json({ detail: 'down' }, { status: 500 })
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

  const selected = () =>
    document.body
      .querySelector('.person-mini button.fam-node[aria-pressed="true"]')
      ?.getAttribute('aria-label')

  it('asks nothing again when the width crosses the phone’s, either way', async () => {
    await openAt(A)
    await turn(true)
    await turn(false)
    expect(asked()).toEqual(['A:family'])
  })

  it('drops a «Try again» answer for the person the page has left', async () => {
    failing = `tree:${A}`
    await openAt(A)
    expect(document.body.querySelector('.person-mini [role="alert"]')).not.toBeNull()
    failing = null
    hold(`tree:${A}:family`)
    ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini button')]
      .find((button) => button.textContent?.trim() === 'Try again')!
      .click()
    await flushPromises()
    await router.push(`/people/${B}`)
    await flushPromises()
    held.get(`tree:${A}:family`)!.release()
    await flushPromises()
    expect(heading()).toContain('Kateryna')
    expect(selected()).toMatch(/^Kateryna/)
    expect(document.body.querySelector('.person-mini [role="alert"]')).toBeNull()
    expect(asked()).toEqual(['A:family', 'A:family', 'B:family'])
  })
})
