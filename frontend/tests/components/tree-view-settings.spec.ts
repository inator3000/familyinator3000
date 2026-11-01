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

import { FormSelect } from '@inator/ui-kit'
import { setTokensFromResponse } from '../../src/api/client'
import { useTreeSettingsStore } from '../../src/stores/treeSettings'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

type Settings = {
  mode: string
  newer_on_top: boolean
  family_sides: boolean
  ancestors: number | null
  descendants: number | null
  minimap?: boolean
  generation_labels?: boolean
}
let stored: Settings
let saveFails: boolean
let settingsFail: boolean
let total: number | null
let slowMode: string | null
/** What the tree answers beyond the fixture: the window it reached, "+N" markers. */
let answer: Record<string, unknown>
/** A save of these fields answers late (after a later request, unless the app waits). */
let slowFields: string[]
/** What the server saw, in order: the saves as they landed and the tree requests. */
let served: string[]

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
const treeWindows = () =>
  requests('/api/tree').map(({ url }) => [url.searchParams.get('up'), url.searchParams.get('down')])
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
      if (patch.mode === slowMode || Object.keys(patch).some((key) => slowFields.includes(key)))
        await new Promise((done) => setTimeout(done, 30))
      stored = { ...stored, ...patch }
      served.push(`saved ${JSON.stringify(patch)}`)
      return Response.json(stored)
    }
    if (settingsFail) return Response.json({ detail: 'down' }, { status: 503 })
    return Response.json(stored)
  }
  if (url.pathname === '/api/tree') {
    const mode = url.searchParams.get('mode') ?? stored.mode
    const bound = (key: string, saved: number | null) =>
      url.searchParams.has(key) ? Number(url.searchParams.get(key)) : saved
    served.push(
      `tree up=${bound('up', stored.ancestors)} down=${bound('down', stored.descendants)}`,
    )
    return Response.json({
      ...mykola,
      mode,
      up: bound('up', stored.ancestors),
      down: bound('down', stored.descendants),
      total: total ?? mykola.people.length,
      ...answer,
    })
  }
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const nodeOf = (given: string) =>
  [...document.body.querySelectorAll<HTMLElement>('button.fam-node')].find((node) =>
    node.getAttribute('aria-label')?.startsWith(given),
  )!
const topOf = (given: string) => Number.parseFloat(nodeOf(given).style.top)
const toolbarButtons = () =>
  [...document.body.querySelectorAll('[role="toolbar"] button')].map(
    (button) => button.getAttribute('aria-label') ?? button.textContent?.trim(),
  )
const idOf = (given: string) => mykola.people.find((person) => person.given === given)!.id

describe('the tree view settings', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    stored = {
      mode: 'direct',
      newer_on_top: true,
      family_sides: true,
      ancestors: null,
      descendants: null,
    }
    answer = {}
    slowFields = []
    served = []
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

  async function open(address = `/tree?focus=${mykola.focus_id}`) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/tree', component: TreeView }],
    })
    await router.push(address)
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

  const switchOf = (label: string) =>
    [...document.body.querySelectorAll('.inator-toggle-field')]
      .find((field) => field.querySelector('.inator-toggle-field__label')?.textContent === label)!
      .querySelector<HTMLElement>('[role="switch"]')!

  const limitFields = () =>
    wrapper!
      .findAllComponents(FormSelect)
      .filter((select) => String(select.props('ariaLabel')).startsWith('Generations of'))
  const limitField = (which: 'ancestors' | 'descendants') =>
    limitFields().find((select) => select.props('ariaLabel') === `Generations of ${which}`)!

  it('opens in the saved view: its relatives, newer generations on top', async () => {
    stored = { ...stored, mode: 'blood' }
    await open()
    expect(treeModes()).toEqual(['blood'])
    // Children above Mykola, his parents below.
    expect(topOf('Petro Mykolaiovych')).toBeLessThan(topOf('Mykola'))
    expect(topOf('Kateryna')).toBeGreaterThan(topOf('Mykola'))
    // All generations by default: the request leaves the bounds to the saved settings.
    expect(treeWindows()).toEqual([[null, null]])
    // The address keeps the focus only.
    expect(Object.keys(wrapper!.vm.$route.query)).toEqual(['focus'])
  })

  it('has no generation steppers on the toolbar any more', async () => {
    await open()
    expect(toolbarButtons()).toEqual([
      expect.stringContaining('Mykola'),
      'View',
      'Export image',
      'Zoom out',
      'Zoom in',
      'Fit the whole tree',
      'Centre on the focus',
      'Research & edit',
    ])
    expect(document.body.querySelector('[role="toolbar"]')?.textContent).not.toMatch(
      /Ancestors|Descendants/,
    )
  })

  it('opens an old link with a window on its focus, the window dropped', async () => {
    const router = await open(`/tree?focus=${mykola.focus_id}&up=5&down=1`)
    expect(treeWindows()).toEqual([[null, null]])
    expect(router.currentRoute.value.query).toEqual({ focus: mykola.focus_id })
    expect(requests('/api/tree')[0]!.url.searchParams.get('focus')).toBe(mykola.focus_id)
  })

  it('shows the generation limits in the view and saves them; the tree follows', async () => {
    stored = { ...stored, ancestors: 1, descendants: 0 }
    await open()
    expect(treeWindows()).toEqual([['1', '0']])
    await openView()
    // Drawn order: newer generations on top, so descendants first.
    expect(limitFields().map((select) => select.props('ariaLabel'))).toEqual([
      'Generations of descendants',
      'Generations of ancestors',
    ])
    expect(limitField('ancestors').props('value')).toBe(1)
    expect(limitField('descendants').props('value')).toBe(0)
    const labels = (limitField('ancestors').props('options') as { label: string }[]).map(
      (option) => option.label,
    )
    expect(labels).toEqual(['All', '0', '1', '2', '3', '4', '5', '6', '7', '8'])

    limitField('ancestors').vm.$emit('update:value', 4)
    await flushPromises()
    expect(patches()).toEqual([{ ancestors: 4 }])
    expect(treeWindows().at(-1)).toEqual(['4', '0'])

    // All generations leaves the bound out, so the server answers from the saved settings:
    // the tree is asked for only after that save has landed, however slow it is.
    slowFields = ['descendants']
    served = []
    limitField('descendants').vm.$emit('update:value', 'all')
    await new Promise((done) => setTimeout(done, 80))
    await flushPromises()
    expect(patches().at(-1)).toEqual({ descendants: null })
    expect(limitField('descendants').props('value')).toBe('all')
    expect(treeWindows().at(-1)).toEqual(['4', null])
    expect(served).toEqual(['saved {"descendants":null}', 'tree up=4 down=null'])
  })

  it('reads the saved view afresh each time the tree opens', async () => {
    await open()
    expect(treeWindows()).toEqual([[null, null]])
    wrapper!.unmount()
    wrapper = null
    // Another device saved a limit in the meantime; the same tab opens the tree again.
    stored = { ...stored, ancestors: 2 }
    await open()
    expect(treeWindows().at(-1)).toEqual(['2', null])
    await openView()
    expect(limitField('ancestors').props('value')).toBe(2)
  })

  it('"+N" at the edge of a limited window saves one generation more', async () => {
    stored = { ...stored, ancestors: 2 }
    answer = { more_up: [{ person_id: idOf('Hryhorii'), hidden: 2 }] }
    await open()
    document.body
      .querySelector<HTMLElement>('[aria-label^="Show 2 more ancestors of Hryhorii"]')!
      .click()
    await flushPromises()
    expect(patches()).toEqual([{ ancestors: 3 }])
    expect(treeWindows().at(-1)).toEqual(['3', null])
    expect(wrapper!.vm.$route.query.focus).toBe(mykola.focus_id)
  })

  it('"+N" refocuses where the window has no edge to grow: all generations, or cut to fit', async () => {
    for (const [ancestors, reached] of [
      [null, null],
      [3, 2],
    ] as const) {
      mocks.fetcher.mockClear()
      setActivePinia(createPinia())
      stored = { ...stored, ancestors }
      answer = { up: reached, more_up: [{ person_id: idOf('Hryhorii'), hidden: 2 }] }
      await open()
      document.body
        .querySelector<HTMLElement>('[aria-label^="Show 2 more ancestors of Hryhorii"]')!
        .click()
      await flushPromises()
      expect(patches()).toEqual([])
      expect(wrapper!.vm.$route.query.focus).toBe(idOf('Hryhorii'))
      wrapper!.unmount()
      wrapper = null
      document.body.innerHTML = ''
    }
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
    const toggle = switchOf('Newer generations on top')
    expect(toggle.getAttribute('aria-checked')).toBe('true')
    // Misaka 19338: a note that changes with the switch says which state it describes.
    const note = () =>
      toggle
        .closest('.inator-toggle-field')!
        .querySelector('.inator-toggle-field__description')!
        .textContent!.trim()
    expect(note()).toBe('On: children above, ancestors below.')
    toggle.click()
    await flushPromises()
    expect(patches()).toEqual([{ newer_on_top: false }])
    expect(note()).toBe('Off: ancestors above, children below.')
    expect(topOf('Kateryna')).toBeLessThan(topOf('Mykola'))
    expect(topOf('Petro Mykolaiovych')).toBeGreaterThan(topOf('Mykola'))
    // The generation limits follow the drawing: ancestors first.
    expect(limitFields().map((select) => select.props('ariaLabel'))).toEqual([
      'Generations of ancestors',
      'Generations of descendants',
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
    stored = { ...stored, mode: 'all', newer_on_top: false, family_sides: false }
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
    const toggle = switchOf('Colour by family side')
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
    stored = { ...stored, mode: 'direct', newer_on_top: true, family_sides: false }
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
      const toggle = document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')!
      toggle.click()
      await flushPromises()
      expect(document.body.querySelector('#tree-legend')!.textContent).toContain('Non-blood')
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  // Misaka 19348: the legend's year samples at the size of the tree's own labels (9.5 px on the
  // phone, where the desktop's 10.5 px read too big).
  it("draws the legend's year samples like the tree's labels: the phone's size on a phone", async () => {
    const small = (selector: string) =>
      [...document.body.querySelectorAll(selector)].map((el) =>
        el.classList.contains('fam-couple-years--small'),
      )
    await open()
    expect(small('.fam-tree__marriage').length).toBeGreaterThan(0)
    expect(
      new Set([...small('.fam-tree__marriage'), ...small('#tree-legend .fam-couple-years')]),
    ).toEqual(new Set([false]))
    wrapper!.unmount()
    wrapper = null
    document.body.innerHTML = ''
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    happy.setViewport({ width: 390, height: 844 })
    try {
      await open()
      document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')!.click()
      await flushPromises()
      expect(small('#tree-legend .fam-couple-years')).toEqual([true, true])
      expect(new Set(small('.fam-tree__marriage'))).toEqual(new Set([true]))
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  // Misaka 19294: «Allow legend closing on desktop (with state save?)».
  describe('the desktop legend', () => {
    const legendCard = () => document.body.querySelector('.tree-legend')
    const reload = async () => {
      wrapper!.unmount()
      wrapper = null
      document.body.innerHTML = ''
      await open()
    }

    it('closes with its ×, and stays closed after a reload', async () => {
      await open()
      expect(legendCard()!.textContent).toContain('Non-blood')
      document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!.click()
      await flushPromises()
      expect(legendCard()).toBeNull()
      expect(document.body.querySelector('button[aria-label="Legend"]')).toBeTruthy()

      await reload()
      expect(legendCard()).toBeNull()
    })

    it('tells the canvas what its corner holds: the legend, then the button that replaces it', async () => {
      // A browser's observer reports the legend's size; happy-dom lays nothing out.
      vi.stubGlobal(
        'ResizeObserver',
        class {
          constructor(private readonly callback: ResizeObserverCallback) {}
          observe() {
            queueMicrotask(() => this.callback([], this as never))
          }
          unobserve() {}
          disconnect() {}
        },
      )
      vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
        this: Element,
      ) {
        if (this.classList.contains('tree-legend')) return { width: 300, height: 60 } as DOMRect
        if (this.classList.contains('tree-legend-open')) return { width: 36, height: 36 } as DOMRect
        return { width: 0, height: 0 } as DOMRect
      })
      try {
        await open()
        const cover = () => wrapper!.findComponent(TreeCanvas).props('coverBottomLeft')
        expect(cover()).toEqual({ w: 312, h: 72 })
        document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!.click()
        await flushPromises()
        expect(cover()).toEqual({ w: 48, h: 48 })
      } finally {
        vi.unstubAllGlobals()
        vi.restoreAllMocks()
      }
    })

    it('has its button in the corner only while closed, and comes back from it after a reload', async () => {
      await open()
      document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!.click()
      await flushPromises()
      await reload()
      const button = () => document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')
      expect(button()!.closest('[role="toolbar"]')).toBeNull()
      button()!.click()
      await flushPromises()
      expect(legendCard()!.textContent).toContain('Non-blood')
      expect(button()).toBeNull()

      await reload()
      expect(legendCard()!.textContent).toContain('Non-blood')
      expect(button()).toBeNull()
    })

    it('knows its corner before any observer reports, so the first fit leaves it clear', async () => {
      // An observer reports after the canvas's own first fit; this one never does.
      vi.stubGlobal(
        'ResizeObserver',
        class {
          observe() {}
          unobserve() {}
          disconnect() {}
        },
      )
      vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
        this: Element,
      ) {
        const legend = this.classList.contains('tree-legend')
        return { width: legend ? 300 : 0, height: legend ? 60 : 0 } as DOMRect
      })
      try {
        await open()
        expect(wrapper!.findComponent(TreeCanvas).props('coverBottomLeft')).toEqual({
          w: 312,
          h: 72,
        })
      } finally {
        vi.unstubAllGlobals()
        vi.restoreAllMocks()
      }
    })

    it('hands the keyboard across between the button and the ×', async () => {
      await open()
      document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!.click()
      await flushPromises()
      expect(document.activeElement?.getAttribute('aria-label')).toBe('Legend')
      document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')!.click()
      await flushPromises()
      expect(document.activeElement?.getAttribute('aria-label')).toBe('Close the legend')
    })
  })

  describe("a phone's toolbar (Misaka 19138)", () => {
    const happy = () =>
      (window as unknown as { happyDOM: { setViewport: (size: object) => void } }).happyDOM
    afterEach(() => happy().setViewport({ width: 1024, height: 768 }))

    it('keeps View, Export and Research & edit in its one row, after the tree tools', async () => {
      happy().setViewport({ width: 390, height: 844 })
      await open()
      expect(toolbarButtons()).toEqual([
        expect.stringContaining('Mykola'),
        'Fit the whole tree',
        'Centre on the focus',
        'Tree view',
        'Export image',
        'Research & edit',
      ])
    })

    it('opens the legend from the bottom-left corner, and its × brings the button back', async () => {
      happy().setViewport({ width: 390, height: 844 })
      await open()
      const button = () => document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')
      expect(button()!.closest('[role="toolbar"]')).toBeNull()
      button()!.click()
      await flushPromises()
      expect(document.body.querySelector('#tree-legend')!.textContent).toContain('Non-blood')
      expect(button()).toBeNull()
      expect(document.activeElement?.getAttribute('aria-label')).toBe('Close the legend')
      document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!.click()
      await flushPromises()
      expect(document.body.querySelector('#tree-legend')).toBeNull()
      expect(button()).toBeTruthy()
      expect(document.activeElement).toBe(button())
    })

    describe('with the person card up', () => {
      // A browser's observers report the sheet and the corner; happy-dom lays nothing out.
      beforeEach(() => {
        vi.stubGlobal(
          'ResizeObserver',
          class {
            constructor(private readonly callback: ResizeObserverCallback) {}
            observe() {
              queueMicrotask(() => this.callback([], this as never))
            }
            unobserve() {}
            disconnect() {}
          },
        )
        vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
          this: Element,
        ) {
          if (this.classList.contains('fam-panel')) return { top: 600 } as DOMRect
          if (this.classList.contains('tree-legend-open'))
            return { width: 36, height: 36 } as DOMRect
          if (this.classList.contains('tree-legend')) return { width: 300, height: 180 } as DOMRect
          return { bottom: 800, width: 0, height: 0 } as DOMRect
        })
        happy().setViewport({ width: 390, height: 844 })
      })
      afterEach(() => {
        vi.unstubAllGlobals()
        vi.restoreAllMocks()
      })
      const cover = () => wrapper!.findComponent(TreeCanvas).props('coverBottomLeft')
      const button = () => document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')
      async function openCard() {
        await open()
        document.body.querySelector<HTMLElement>('button.fam-node[data-person]')!.click()
        await flushPromises()
      }

      it('stands the button and the legend on the card, and tells the canvas so', async () => {
        await openCard()
        expect(button()!.style.bottom).toBe('208px')
        expect(cover()).toEqual({ w: 46, h: 244 })
        button()!.click()
        await flushPromises()
        const legend = document.body.querySelector<HTMLElement>('.tree-legend--mobile')!
        expect(legend.style.bottom).toBe('208px')
        expect(cover()).toEqual({ w: 310, h: 388 })
      })

      it('leaves the corner while the card is opened up, and brings it back after', async () => {
        await openCard()
        const more = [...document.body.querySelectorAll<HTMLElement>('.fam-panel button')].find(
          (item) => item.textContent?.includes('Relatives and more'),
        )!
        more.click()
        await flushPromises()
        expect(button()).toBeNull()
        expect(cover()).toEqual({ w: 0, h: 0 })
        more.click()
        await flushPromises()
        expect(button()).toBeTruthy()

        // An open legend steps aside the same way, and is still open after.
        button()!.click()
        await flushPromises()
        more.click()
        await flushPromises()
        expect(document.body.querySelector('#tree-legend')).toBeNull()
        expect(button()).toBeNull()
        more.click()
        await flushPromises()
        expect(document.body.querySelector('#tree-legend')).toBeTruthy()
      })
    })

    it('moves Export into the View sheet under 375 px, where it still opens the export', async () => {
      happy().setViewport({ width: 360, height: 780 })
      await open()
      expect(toolbarButtons()).not.toContain('Export image')
      expect(toolbarButtons()).toContain('Tree view')
      expect(toolbarButtons()).toContain('Research & edit')
      document.body.querySelector<HTMLElement>('[role="toolbar"] [aria-label="Tree view"]')!.click()
      await flushPromises()
      const row = [...document.body.querySelectorAll<HTMLElement>('.fam-row-title')].find(
        (title) => title.textContent === 'Export image',
      )!
      row.click()
      await flushPromises()
      // The export's own window opens, and the View sheet closes under it.
      expect(document.body.querySelector('[role="radiogroup"][aria-label="Format"]')).toBeTruthy()
      expect(
        document.body
          .querySelector('[role="toolbar"] [aria-label="Tree view"]')!
          .getAttribute('aria-expanded'),
      ).toBe('false')
    })
  })

  describe('the minimap and the generation labels', () => {
    // happy-dom lays nothing out: the canvas gets a desktop size, tall enough for every row's
    // label (the labels only draw wholly inside the free band).
    beforeEach(() => {
      vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1000)
      vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(760)
      stored = { ...stored, minimap: true, generation_labels: true }
    })
    const labels = () =>
      [...document.body.querySelectorAll('[aria-label="Generations"] [role="listitem"]')].map(
        (item) => item.textContent,
      )
    const minimap = () => document.body.querySelector('.fam-minimap')
    async function zoomIn() {
      const button = document.body.querySelector<HTMLElement>('button[aria-label="Zoom in"]')!
      for (let i = 0; i < 10 && !minimap(); i++) {
        button.click()
        await flushPromises()
      }
    }

    it('turns each overlay off from the View and keeps that as the default', async () => {
      await open()
      // Newer generations on top: Mykola's grandchildren head the strip.
      expect(labels()[0]).toBe('Grandchildren')
      expect(labels()).toContain('Mykola')
      await zoomIn()
      expect(minimap()).not.toBeNull()

      await openView()
      switchOf('Generation labels').click()
      await flushPromises()
      expect(patches()).toEqual([{ generation_labels: false }])
      expect(labels()).toEqual([])
      expect(minimap()).not.toBeNull()

      switchOf('Minimap').click()
      await flushPromises()
      expect(patches()).toEqual([{ generation_labels: false }, { minimap: false }])
      expect(stored).toMatchObject({ minimap: false, generation_labels: false })
      expect(minimap()).toBeNull()
      // Only the drawing changes: no new request for the tree.
      expect(treeModes()).toEqual(['direct'])
    })

    it('opens without them when they were turned off', async () => {
      stored = { ...stored, minimap: false, generation_labels: false }
      await open()
      await zoomIn()
      expect(labels()).toEqual([])
      expect(minimap()).toBeNull()
    })
  })
})
