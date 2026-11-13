import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

import type { Tree, TreePath } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import TreeView from '../../src/views/tree/TreeView.vue'
import { useTreeSettingsStore } from '../../src/stores/treeSettings'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'
import { signInAs } from '../support/signIn'
import { device, expectNoTooltip, expectTooltip } from '../support/tooltips'

// The desktop person panel closes with its × (Misaka 18969, item 3): the panel and the
// selection ring go, the tree takes the freed width, a card click opens it again, Esc closes it
// after a menu and a path, and a reload of the same tree keeps it closed.

const id = (given: string, generation: number) =>
  mykola.people.find((p) => p.given === given && p.generation === generation)!.id
const ANDRII = id('Andrii', 2)
const PETRO = id('Petro', 1)
const MYKOLA = id('Mykola', 0)
const OLHA = id('Olha', 1)
const familyOf = (child: string) =>
  mykola.families.find((f) => f.children.some((c) => c.person_id === child))!.id

const SETTINGS = {
  mode: 'blood',
  newer_on_top: false,
  family_sides: false,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: false,
  generation_labels: true,
}
let stored: typeof SETTINGS & Record<string, unknown>
/** Whose record has two families of their own (the panel's "Edit family…" menu). */
let twoFamilies: string | null = null

function tree(focus: string | null): Tree {
  return {
    ...mykola,
    focus_id: focus ?? mykola.focus_id,
    mode: 'blood',
    up: null,
    down: null,
    total: mykola.people.length,
    home_id: ANDRII,
    people: mykola.people.map((person) => ({ ...person, city: null, kinship: null })),
  } as unknown as Tree
}
const PATH_TO_PETRO: TreePath = {
  kinship: { name: 'father', coefficient: '1/2', blood: true },
  people: [ANDRII, PETRO],
  links: [{ from_id: ANDRII, to_id: PETRO, kind: 'parent', family_id: familyOf(ANDRII) }],
  turn_partners: [],
}

function calls(path: string) {
  return mocks.fetcher.mock.calls
    .map(
      ([input]) => new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
    )
    .filter((url) => url.pathname === path)
}

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
  const method = ((input instanceof Request ? input.method : init?.method) ?? 'GET').toUpperCase()
  if (url.pathname === '/api/me/tree-settings') {
    if (method === 'PATCH') stored = { ...stored, ...JSON.parse(String(init?.body)) }
    return Response.json(stored)
  }
  if (url.pathname === '/api/tree') return Response.json(tree(url.searchParams.get('focus')))
  if (url.pathname === '/api/tree/path') {
    const ok = url.searchParams.get('from') === ANDRII && url.searchParams.get('to') === PETRO
    return ok ? Response.json(PATH_TO_PETRO) : Response.json({ detail: 'no' }, { status: 404 })
  }
  const person = url.pathname.match(/^\/api\/people\/([0-9a-f-]{36})$/)?.[1]
  if (person) {
    const p = mykola.people.find((entry) => entry.id === person)!
    const own = (family_id: string) => ({ family_id, partner: null, kind: 'married', children: [] })
    return Response.json({
      ...p,
      events: [],
      conflicts: [],
      relatives: {
        step_parents: [],
        parents: [],
        families: person === twoFamilies ? [own('f-1'), own('f-2')] : [],
        siblings: [],
      },
      media: [],
      places: [],
      sources: [],
      // Research mode's suggestions read these.
      missing_parents: { family_id: null, missing: 0, father: false, mother: false },
    })
  }
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const cards = () => [...document.body.querySelectorAll<HTMLElement>('button.fam-node')]
const cardOf = (personId: string) => {
  const p = mykola.people.find((entry) => entry.id === personId)!
  return cards().find((card) =>
    card.getAttribute('aria-label')?.startsWith(`${p.display_name}, ${p.lifespan}`),
  )!
}
const panel = () => document.body.querySelector<HTMLElement>('aside.fam-panel')
const panelFor = () => panel()?.getAttribute('aria-label') ?? null
const nameOf = (personId: string) => mykola.people.find((p) => p.id === personId)!.display_name
const pressed = () => cards().filter((card) => card.getAttribute('aria-pressed') === 'true')
const closeButton = () => panel()?.querySelector<HTMLElement>('button[aria-label="Close"]')
const banner = () => document.body.querySelector('[role="status"].tree-path-banner')
const escape = (target: EventTarget = window) =>
  target.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))

// The suites share one mounted tree page.
let wrapper: ReturnType<typeof mount> | null = null
let router: Router

beforeEach(() => {
  document.body.innerHTML = ''
  stored = { ...SETTINGS }
  twoFamilies = null
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(reply)
  setActivePinia(createPinia())
  signInAs('editor')
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function open(focus = mykola.focus_id) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/tree', component: TreeView },
      { path: '/people/:id', component: { template: '<p>person</p>' } },
    ],
  })
  await router.push(`/tree?focus=${focus}`)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}
async function click(element: HTMLElement, init: MouseEventInit = {}) {
  element.dispatchEvent(new MouseEvent('click', { bubbles: true, ...init }))
  await flushPromises()
}

// Misaka 20859: the width said nothing about touch, so a wide touch tablet kept the tooltip
// standing over the canvas after a tap.
describe('the tree’s tooltips', () => {
  // The legend starts open on a wide screen; closed, its button stands in the corner.
  beforeEach(() => localStorage.setItem('familyinator.tree.legend', 'closed'))
  afterEach(() => {
    localStorage.removeItem('familyinator.tree.legend')
    vi.unstubAllGlobals()
  })
  const LABELS = {
    'Export image': 'Export image',
    'Fit the whole tree': 'Fit the whole tree',
    'Centre on the focus': 'Centre on the focus',
    'Research & edit': 'Research & edit',
    Legend: 'Show the legend',
    Close: 'Close',
  }
  const named = (name: string) => document.body.querySelector(`button[aria-label="${name}"]`)!

  it('stay away after a tap on a wide touch screen', async () => {
    device({ hover: false })
    await open()
    for (const name of Object.keys(LABELS)) await expectNoTooltip(named(name))
  })

  it('name the buttons to a mouse', async () => {
    device({ hover: true })
    await open()
    for (const [name, label] of Object.entries(LABELS)) await expectTooltip(named(name), label)
  })

  it('name the buttons to a mouse in a narrow window too', async () => {
    device({ hover: true, narrow: true })
    await open()
    await expectTooltip(named('Fit the whole tree'), 'Fit the whole tree')
  })
})

describe('the desktop person panel’s ×', () => {
  it('closes the panel and the selection; a click on any card opens it again', async () => {
    await open()
    expect(panelFor()).toBe(`Selected: ${nameOf(MYKOLA)}`)
    expect(pressed()).toEqual([cardOf(MYKOLA)])
    await click(closeButton()!)
    expect(panel()).toBeNull()
    expect(pressed()).toEqual([])
    // The keyboard stays on the tree, on the card that was selected.
    expect(document.activeElement).toBe(cardOf(MYKOLA))
    await click(cardOf(OLHA))
    expect(panelFor()).toBe(`Selected: ${nameOf(OLHA)}`)
    expect(pressed()).toEqual([cardOf(OLHA)])
  })

  it('draws a shift-clicked path from you with the panel closed', async () => {
    await open()
    await click(closeButton()!)
    await click(cardOf(PETRO), { shiftKey: true })
    expect(calls('/api/tree/path').map((url) => url.search)).toEqual([
      `?from=${ANDRII}&to=${PETRO}&relation_language=en`,
    ])
    expect(banner()?.textContent?.trim()).toMatch(/^Petro is your father/)
    expect(panelFor()).toBe(`Selected: ${nameOf(PETRO)}`)
  })

  it('lets Esc close an open menu first, then clear the path, then close the panel', async () => {
    twoFamilies = PETRO
    await open()
    await click(cardOf(ANDRII))
    await click(cardOf(PETRO), { shiftKey: true })
    expect(banner()).toBeTruthy()
    // The panel edits in research mode.
    await click(document.body.querySelector<HTMLElement>('[aria-label="Research & edit"]')!)
    const trigger = [...document.body.querySelectorAll<HTMLElement>('button')].find(
      (b) => b.textContent?.trim() === 'Edit family…',
    )!
    trigger.click()
    await flushPromises()
    expect(document.body.querySelector('.n-dropdown-menu')).toBeTruthy()
    // The menu takes the first press: the path and the panel stay.
    escape(trigger)
    await flushPromises()
    expect(banner()).toBeTruthy()
    expect(panel()).toBeTruthy()
    escape()
    await flushPromises()
    expect(banner()).toBeNull()
    expect(panel()).toBeTruthy()
    escape()
    await flushPromises()
    expect(panel()).toBeNull()
    expect(pressed()).toEqual([])
  })

  it('leaves Esc typed in the focus picker’s search to it: the path and the panel stay', async () => {
    await open()
    await click(cardOf(ANDRII))
    await click(cardOf(PETRO), { shiftKey: true })
    expect(banner()).toBeTruthy()
    document.body.querySelector<HTMLElement>('button.fam-picker')!.click()
    await flushPromises()
    const search = document.body.querySelector<HTMLElement>(
      'input[aria-label="Find on tree"], [aria-label="Find on tree"] input',
    )!
    escape(search)
    await flushPromises()
    expect(banner()).toBeTruthy()
    expect(panelFor()).toBe(`Selected: ${nameOf(PETRO)}`)
  })

  it('lets Esc close the export dialog without touching the path or the panel', async () => {
    await open()
    await click(cardOf(ANDRII))
    await click(cardOf(PETRO), { shiftKey: true })
    document.body.querySelector<HTMLElement>('.tree-toolbar [aria-label="Export image"]')!.click()
    await flushPromises()
    const modal = document.body.querySelector<HTMLDialogElement>('dialog[open]')!
    expect(modal).toBeTruthy()
    escape(modal)
    modal.dispatchEvent(new Event('cancel', { cancelable: true }))
    await flushPromises()
    await vi.waitFor(() => expect(modal.open).toBe(false))
    expect(banner()).toBeTruthy()
    expect(panelFor()).toBe(`Selected: ${nameOf(PETRO)}`)
  })

  it('stays closed when the same tree reloads, and opens on a new focus', async () => {
    await open()
    await click(closeButton()!)
    const loads = calls('/api/tree').length
    // A setting reloads the same tree.
    await useTreeSettingsStore().update({ ancestors: 2 })
    await flushPromises()
    expect(calls('/api/tree').length).toBeGreaterThan(loads)
    expect(panel()).toBeNull()
    // Moving the focus (the picker, the address, back and forward) opens it on that person.
    await router.push(`/tree?focus=${OLHA}`)
    await flushPromises()
    expect(panelFor()).toBe(`Selected: ${nameOf(OLHA)}`)
  })

  it('fits the tree into the whole width once the panel is closed', async () => {
    // happy-dom lays nothing out: a desktop canvas, narrow enough that the width decides.
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(900)
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(2000)
    await open()
    const fit = document.body.querySelector<HTMLElement>('[aria-label="Fit the whole tree"]')!
    /** The fitted tree's right edge on screen: its rightmost card through the layer's transform. */
    const rightEdge = () => {
      const layer = document.body.querySelector<HTMLElement>('.fam-tree__layer')!
      const [x, , k] = layer.style.transform.match(/-?[\d.]+/g)!.map(Number)
      const right = Math.max(
        ...cards().map((card) => parseFloat(card.style.left) + parseFloat(card.style.width)),
      )
      return x! + right * k!
    }
    await click(fit)
    // The docked panel takes 328 px and its margins on the right.
    expect(rightEdge()).toBeLessThanOrEqual(900 - 352)
    await click(closeButton()!)
    await click(fit)
    expect(rightEdge()).toBeGreaterThan(900 - 100)
  })
})

describe("a phone's legend", () => {
  // Rei #74 r1, Misaka 20820: from its bottom corner the legend stays below the path's banner.
  it("stops below the path's banner, however tall it gets", async () => {
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    try {
      // A phone draws no shift-clicked path: draw it wide, then narrow the window to a phone.
      await open()
      await click(closeButton()!)
      await click(cardOf(PETRO), { shiftKey: true })
      happy.setViewport({ width: 390, height: 844 })
      await flushPromises()
      expect(banner()).toBeTruthy()
      await click(document.body.querySelector<HTMLElement>('button[aria-label="Legend"]')!)
      const legend = document.body.querySelector<HTMLElement>('.tree-legend--mobile')!
      const reserved = Number(/calc\(100% - (\d+)px\)/.exec(legend.style.maxHeight)![1])
      expect(reserved - Number.parseFloat(legend.style.bottom)).toBeGreaterThan(
        Number.parseFloat(banner()!.style.top),
      )
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })
})
