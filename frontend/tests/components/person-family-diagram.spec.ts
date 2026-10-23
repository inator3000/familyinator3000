import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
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
import { useFamilyDiagram } from '../../src/lib/familyDiagram'
import PersonView from '../../src/views/people/PersonView.vue'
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
      { path: '/person/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(`/person/${record.id}`)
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
      [`/person/${id}`, '_blank', 'noopener'],
      [`/person/${id}`, '_blank', 'noopener'],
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
    const cards = [
      ...document.body.querySelectorAll<HTMLAnchorElement>('.person-mini a.fam-phone-card'),
    ]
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

  it('opens the full tree centred on whoever is tapped', async () => {
    newerOnTop = true
    await open()
    const fedir = mykolaTree.people.find((person) => person.given === 'Fedir')!
    const card = [
      ...document.body.querySelectorAll<HTMLAnchorElement>('.person-mini a.fam-phone-card'),
    ].find((link) => link.textContent?.includes('Fedir'))!
    expect(card.getAttribute('href')).toBe(`/tree?focus=${fedir.id}`)
    expect(card.getAttribute('aria-label')).toMatch(/^Fedir .*Open in the tree$/)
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
  const phoneCards = () => document.body.querySelectorAll('.person-mini a.fam-phone-card').length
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

  it('asks again after a crossing while an older, superseded request is still out', async () => {
    let release: () => void = () => {}
    const gate = new Promise<void>((resolve) => (release = resolve))
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x')
      if (url.pathname === '/api/tree' && modes().length === 1) await gate
      return respond(input)
    })
    let diagram: ReturnType<typeof useFamilyDiagram> | null = null
    wrapper = mount(
      defineComponent({
        setup() {
          diagram = useFamilyDiagram()
          return () => h('div')
        },
      }),
    )
    const first = diagram!.load(mykolaTree.focus_id)
    await diagram!.load(mykolaTree.focus_id)
    await turn(true)
    release()
    await first
    await flushPromises()
    expect(modes()).toEqual(['family', 'family', 'direct'])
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
