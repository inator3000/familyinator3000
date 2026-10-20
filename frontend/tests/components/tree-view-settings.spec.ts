import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, error: vi.fn() }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: mocks.error, warning: vi.fn() }),
}))

import { setTokensFromResponse } from '../../src/api/client'
import { useTreeSettingsStore } from '../../src/stores/treeSettings'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

type Settings = { mode: string; newer_on_top: boolean; family_sides: boolean }
let stored: Settings
let saveFails: boolean
let settingsFail: boolean
let total: number | null
let slowMode: string | null

function requests(path: string, method = 'GET'): { url: URL; body: unknown }[] {
  return mocks.fetcher.mock.calls
    .map(([input, init]) => {
      const request = input instanceof Request ? input : null
      return {
        url: new URL(String(request ? request.url : input), 'https://family.example.test'),
        method: (request?.method ?? init?.method ?? 'GET').toUpperCase(),
        body: init?.body ? JSON.parse(String(init.body)) : null,
      }
    })
    .filter((call) => call.url.pathname === path && call.method === method)
}
const treeModes = () => requests('/api/tree').map(({ url }) => url.searchParams.get('mode'))
const patches = () => requests('/api/me/tree-settings', 'PATCH').map(({ body }) => body)

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  const method = ((input instanceof Request ? input.method : init?.method) ?? 'GET').toUpperCase()
  if (url.pathname === '/api/me/tree-settings') {
    if (method === 'PATCH') {
      if (saveFails) return Response.json({ detail: 'down' }, { status: 503 })
      const patch = JSON.parse(String(init?.body))
      // A slow save: the server applies it after a later one unless the app waits.
      if (patch.mode === slowMode) await new Promise((done) => setTimeout(done, 30))
      stored = { ...stored, ...patch }
      return Response.json(stored)
    }
    if (settingsFail) return Response.json({ detail: 'down' }, { status: 503 })
    return Response.json(stored)
  }
  if (url.pathname === '/api/tree') {
    const mode = url.searchParams.get('mode') ?? stored.mode
    return Response.json({ ...mykola, mode, total: total ?? mykola.people.length })
  }
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const nodeOf = (given: string) =>
  [...document.body.querySelectorAll<HTMLElement>('button.fam-node')].find((node) =>
    node.getAttribute('aria-label')?.startsWith(given),
  )!
const topOf = (given: string) => Number.parseFloat(nodeOf(given).style.top)
const steppers = () =>
  [...document.body.querySelectorAll('.tree-step')]
    .map((button) => button.getAttribute('aria-label'))
    .filter((label) => label?.startsWith('Fewer'))

describe('the tree view settings', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    stored = { mode: 'direct', newer_on_top: true, family_sides: true }
    saveFails = false
    settingsFail = false
    total = null
    slowMode = null
    mocks.fetcher.mockReset()
    mocks.error.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/tree', component: TreeView }],
    })
    await router.push(`/tree?focus=${mykola.focus_id}&up=3&down=2`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    return router
  }

  async function openView() {
    const trigger = [...document.body.querySelectorAll('button')].find(
      (button) => button.textContent?.trim() === 'View',
    )!
    trigger.click()
    await flushPromises()
  }

  const radio = (label: string) =>
    [...document.body.querySelectorAll<HTMLElement>('[role="radio"]')].find(
      (item) => item.textContent?.trim() === label,
    )!

  it('opens in the saved view: its relatives, newer generations on top', async () => {
    stored = { mode: 'blood', newer_on_top: true, family_sides: true }
    await open()
    expect(treeModes()).toEqual(['blood'])
    // Children above Mykola, his parents below; the steppers read top to bottom.
    expect(topOf('Petro Mykolaiovych')).toBeLessThan(topOf('Mykola'))
    expect(topOf('Kateryna')).toBeGreaterThan(topOf('Mykola'))
    expect(steppers()).toEqual([
      'Fewer generations of descendants',
      'Fewer generations of ancestors',
    ])
    // The address keeps the focus and the window only.
    expect(Object.keys(wrapper!.vm.$route.query).sort()).toEqual(['down', 'focus', 'up'])
  })

  it('applies a mode at once and keeps it as the default', async () => {
    const router = await open()
    await openView()
    radio('All').click()
    await flushPromises()
    expect(patches()).toEqual([{ mode: 'all' }])
    expect(treeModes()).toEqual(['direct', 'all'])
    expect(document.body.textContent).toContain('partners’ families, in-laws')
    expect(router.currentRoute.value.query.mode).toBeUndefined()
  })

  it('turns the tree the classic way up and back', async () => {
    await open()
    await openView()
    const toggle = document.body.querySelector<HTMLElement>('[role="switch"]')!
    expect(toggle.getAttribute('aria-checked')).toBe('true')
    toggle.click()
    await flushPromises()
    expect(patches()).toEqual([{ newer_on_top: false }])
    expect(topOf('Kateryna')).toBeLessThan(topOf('Mykola'))
    expect(topOf('Petro Mykolaiovych')).toBeGreaterThan(topOf('Mykola'))
    expect(steppers()).toEqual([
      'Fewer generations of ancestors',
      'Fewer generations of descendants',
    ])
    // The layout only turns over: no new request for the tree.
    expect(treeModes()).toEqual(['direct'])
  })

  it('goes back to the saved view when the save fails, and says so', async () => {
    await open()
    await openView()
    saveFails = true
    radio('Blood').click()
    await flushPromises()
    expect(mocks.error).toHaveBeenCalledWith('Couldn’t save the tree view. Try again.')
    expect(radio('Direct').getAttribute('aria-checked')).toBe('true')
    expect(treeModes().at(-1)).toBe('direct')
    expect(useTreeSettingsStore().mode).toBe('direct')
  })

  it('falls back to the defaults when the settings cannot load', async () => {
    settingsFail = true
    stored = { mode: 'all', newer_on_top: false, family_sides: false }
    await open()
    expect(treeModes()).toEqual(['direct'])
    expect(topOf('Petro Mykolaiovych')).toBeLessThan(topOf('Mykola'))
  })

  it('says how many relatives the capped view leaves out', async () => {
    total = 900
    await open()
    expect(document.body.textContent).toContain(
      `Showing ${mykola.people.length} of 900 relatives — fewer generations show everyone.`,
    )
  })

  it('saves two quick choices in order, so the last one stays', async () => {
    await open()
    await openView()
    slowMode = 'direct_siblings'
    radio('Siblings').click()
    radio('All').click()
    await new Promise((done) => setTimeout(done, 80))
    await flushPromises()
    expect(patches()).toEqual([{ mode: 'direct_siblings' }, { mode: 'all' }])
    expect(stored.mode).toBe('all')
    expect(useTreeSettingsStore().mode).toBe('all')
    expect(treeModes().at(-1)).toBe('all')
  })

  const stripeOf = (given: string) =>
    nodeOf(given).querySelector<HTMLElement>('.fam-node__stripe')?.style.background ?? null
  const legendSides = () =>
    [...document.body.querySelectorAll('.tree-legend [aria-label="Family sides"] li')].map((li) =>
      li.textContent?.trim(),
    )

  it('marks each card with its family side and names the sides in the legend', async () => {
    await open()
    // Mykola's father's parents, his mother with her second husband and their daughter, his
    // wife's parents; Mykola, his wife and their children stay plain.
    expect(stripeOf('Hryhorii')).toBe('var(--fam-side-paternal)')
    expect(stripeOf('Petro Hryhorovych')).toBe('var(--fam-side-paternal)')
    expect(stripeOf('Kateryna')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Stepan')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Lidiia')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Ivan Petrovych')).toBe('var(--fam-side-partner-paternal)')
    expect(stripeOf('Oleksandra')).toBe('var(--fam-side-partner-maternal)')
    for (const given of ['Mykola', 'Hanna', 'Petro Mykolaiovych', 'Olha']) {
      expect(stripeOf(given), given).toBeNull()
    }
    expect(nodeOf('Kateryna').getAttribute('aria-label')).toContain('mother’s side')
    expect(legendSides()).toEqual([
      'Father’s side',
      'Mother’s side',
      'Hanna’s father’s side',
      'Hanna’s mother’s side',
    ])
  })

  it('turns the family-side colours off and keeps that as the default', async () => {
    await open()
    await openView()
    const toggle = [...document.body.querySelectorAll<HTMLElement>('[role="switch"]')].at(-1)!
    expect(toggle.getAttribute('aria-checked')).toBe('true')
    toggle.click()
    await flushPromises()
    expect(patches()).toEqual([{ family_sides: false }])
    expect(stored.family_sides).toBe(false)
    expect(stripeOf('Kateryna')).toBeNull()
    expect(document.body.querySelectorAll('.fam-node__stripe')).toHaveLength(0)
    expect(legendSides()).toEqual([])
    // Only the drawing changes: no new request for the tree.
    expect(treeModes()).toEqual(['direct'])
  })

  it('opens without the colours when they were turned off', async () => {
    stored = { mode: 'direct', newer_on_top: true, family_sides: false }
    await open()
    expect(document.body.querySelectorAll('.fam-node__stripe')).toHaveLength(0)
    expect(document.body.querySelector('.tree-legend')!.textContent).not.toContain('side')
  })

  it("names the dotted non-blood lines in the tree's legend, on a phone too", async () => {
    await open()
    expect(document.body.querySelector('.tree-legend')!.textContent).toContain('Non-blood')
    wrapper!.unmount()
    wrapper = null
    document.body.innerHTML = ''
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    happy.setViewport({ width: 390, height: 844 })
    try {
      await open()
      const toggle = document.body.querySelector<HTMLElement>('.tree-legend__toggle')!
      toggle.click()
      await flushPromises()
      expect(document.body.querySelector('#tree-legend')!.textContent).toContain('Non-blood')
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })
})
