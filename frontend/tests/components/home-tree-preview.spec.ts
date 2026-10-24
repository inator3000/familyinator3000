import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { summary } from '../support/proofFixtures'

let familySides = true
const dashboard = {
  today: '2026-10-21',
  totals: {
    people: mykolaTree.people.length,
    families: mykolaTree.families.length,
    events: 0,
    living: 0,
    generations: 3,
    sources: 0,
    first_birth_year: null,
    last_birth_year: null,
  },
  research: {
    missing_parents: 0,
    with_conflicts: 0,
    without_birth_date: 0,
    without_parents: 0,
    without_sources: 0,
    unsourced_events: 0,
    unsourced_names: 0,
    unsourced_facts: 0,
    unsourced_people: 0,
  },
  home: {
    person: summary({ id: mykolaTree.focus_id, given: 'Mykola' }),
    parents: 2,
    partners: 1,
    children: 0,
  },
  coverage: [],
  on_this_day: [],
  recent: [],
}

function respond(input: unknown): Response {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/dashboard') return Response.json(dashboard)
  if (url.pathname === '/api/tree')
    return Response.json({ ...mykolaTree, mode: 'family', total: mykolaTree.people.length })
  if (url.pathname === '/api/me/tree-settings')
    return Response.json({ mode: 'all', newer_on_top: true, family_sides: familySides })
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

let wrapper: ReturnType<typeof mount> | null = null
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

async function openHome() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: DashboardView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push('/')
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

const stripeOf = (given: string) =>
  [...document.body.querySelectorAll<HTMLElement>('.home-tree button.fam-node')]
    .find((node) => node.getAttribute('aria-label')?.startsWith(given))!
    .querySelector<HTMLElement>('.fam-node__stripe')?.style.background ?? null

describe('the tree preview on the dashboard', () => {
  it('leaves opening the tree to the main menu: the home card has no tree button', async () => {
    await openHome()
    const card = document.body.querySelector('.home-person')!
    expect(card.textContent).toContain('Home person')
    expect(card.querySelector('a[href^="/tree"], button[aria-label="Open tree"]')).toBeNull()
    expect(card.textContent).not.toContain('Open tree')
  })

  it('opens a person in a new tab on Cmd/Ctrl+click or a middle click, as a link would', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    await openHome()
    const card = [
      ...document.body.querySelectorAll<HTMLElement>('.home-tree button.fam-node'),
    ].find((node) => node.getAttribute('aria-label')?.startsWith('Kateryna'))!
    const id = mykolaTree.people.find((person) => person.given === 'Kateryna')!.id
    card.dispatchEvent(
      new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true, metaKey: true }),
    )
    card.dispatchEvent(new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }))
    await flushPromises()
    expect(open.mock.calls).toEqual([
      [`/people/${id}`, '_blank', 'noopener'],
      [`/people/${id}`, '_blank', 'noopener'],
    ])
    // The dashboard itself stays.
    expect(document.body.querySelector('.home-person')).not.toBeNull()
    open.mockRestore()
  })

  it('marks the family sides of the home person, unless the member turned them off', async () => {
    await openHome()
    expect(stripeOf('Kateryna')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Mykola')).toBeNull()
    wrapper?.unmount()
    document.body.innerHTML = ''
    setActivePinia(createPinia())
    familySides = false
    await openHome()
    expect(document.body.querySelectorAll('.home-tree .fam-node')).not.toHaveLength(0)
    expect(document.body.querySelectorAll('.home-tree .fam-node__stripe')).toHaveLength(0)
    familySides = true
  })
})

describe('the tree preview on a phone (up to 600 px)', () => {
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

  it('shows the home person’s parents, grandparents and children, each a link into the tree', async () => {
    await openHome()
    const tree = mocks.fetcher.mock.calls
      .map(([input]) => new URL(String(input instanceof Request ? input.url : input), 'https://x'))
      .find((url) => url.pathname === '/api/tree')!
    expect(Object.fromEntries(tree.searchParams)).toMatchObject({
      up: '2',
      down: '1',
      mode: 'direct',
    })
    const cards = [
      ...document.body.querySelectorAll<HTMLAnchorElement>('.home-tree a.fam-phone-card'),
    ]
    expect(cards).toHaveLength(10)
    const kateryna = mykolaTree.people.find((person) => person.given === 'Kateryna')!
    expect(cards.find((card) => card.textContent?.includes('Kateryna'))!.getAttribute('href')).toBe(
      `/tree?focus=${kateryna.id}`,
    )
    expect(document.body.querySelector('.home-tree .fam-tree')).toBeNull()
  })
})
