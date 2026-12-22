import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  // How often the app placed a popover again (the focus picker, once its list arrives).
  return { fetcher, places: 0 }
})
vi.mock('@inator3000/ui-kit/v2', async (original) => {
  const kit = await original<typeof import('@inator3000/ui-kit/v2')>()
  return {
    ...kit,
    useAnchoredPopover: (options: Parameters<typeof kit.useAnchoredPopover>[0]) => {
      const anchored = kit.useAnchoredPopover(options)
      return {
        ...anchored,
        place: () => {
          mocks.places++
          anchored.place()
        },
      }
    },
  }
})

import type { Tree } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import TreeView from '../../src/views/tree/TreeView.vue'
import { useTreeSettingsStore } from '../../src/stores/treeSettings'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'
import { failOnce, tryAgain } from '../support/loadRetry'

// On the tree page:
// - the search (top left) finds a drawn person where they are: selected, the card pulses, a pan
//   only when it is off-screen; the focus and the address stay. Someone the window does not draw
//   says "not on this view", and picking them refocuses, as before;
// - after an add or an edit the view stays where the member works, instead of jumping back to the
//   focus ("You");
// - Cmd+click (Mac) / Ctrl+click and a middle click on a card open the profile in a new tab.

const id = (given: string, generation: number) =>
  mykola.people.find((p) => p.given === given && p.generation === generation)!.id
const MYKOLA = id('Mykola', 0)
const OLHA = id('Olha', 1)
const PETRO = id('Petro', 1)
const HRYHORII = id('Hryhorii', -2)
const IRYNA = id('Iryna', 2)
const ANDRII = id('Andrii', 2)
const FATHER = id('Petro', -1)
const record = (personId: string) => mykola.people.find((p) => p.id === personId)!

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
  generation_labels: false,
}

/** The member's tree settings, as the server keeps them. */
let stored: typeof SETTINGS & Record<string, unknown> = { ...SETTINGS }
/** Iryna is drawn only once she is "added", or when she is the focus. */
let irynaDrawn = false
/** What the picker lists. */
let listed: string[] = []

function tree(focus: string | null): Tree {
  const withIryna = irynaDrawn || focus === IRYNA
  return {
    ...mykola,
    focus_id: focus ?? mykola.focus_id,
    mode: 'blood',
    up: null,
    down: null,
    total: mykola.people.length,
    home_id: ANDRII,
    people: mykola.people
      .filter((person) => withIryna || person.id !== IRYNA)
      .map((person) => ({ ...person, city: null, kinship: null })),
    families: mykola.families.map((family) => ({
      ...family,
      children: family.children.filter((child) => withIryna || child.person_id !== IRYNA),
    })),
  } as unknown as Tree
}

/** The person's record, as the API and the edit drawer give it. Mykola has his father. */
const full = (personId: string) => ({
  ...record(personId),
  events: [],
  conflicts: [],
  relatives: {
    step_parents: [],
    parents:
      personId === MYKOLA
        ? [
            {
              family_id: 'f-parents',
              parents: [{ person: { ...record(FATHER), portrait_url: null }, relation: 'birth' }],
            },
          ]
        : [],
    families: [],
    siblings: [],
  },
  media: [],
  places: [],
  sources: [],
})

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
  if (url.pathname === '/api/people')
    return Response.json({
      items: listed.map((personId) => ({ ...record(personId), portrait_url: null })),
      total: listed.length,
      has_more: false,
      next_cursor: null,
    })
  const person = url.pathname.match(/^\/api\/people\/([0-9a-f-]{36})$/)?.[1]
  if (person) return Response.json(full(person))
  return Response.json({ detail: 'not here' }, { status: 404 })
}

// happy-dom lays nothing out: a desktop canvas, small enough that a card two generations away
// from the one in the middle is off-screen.
const WIDTH = 900
const HEIGHT = 420

const cards = () => [...document.body.querySelectorAll<HTMLElement>('button.fam-node')]
const cardOf = (personId: string) => {
  const p = record(personId)
  return cards().find((card) =>
    card.getAttribute('aria-label')?.startsWith(`${p.display_name}, ${p.lifespan}`),
  )
}
const panelFor = () =>
  document.body.querySelector<HTMLElement>('aside.fam-panel')?.getAttribute('aria-label') ?? null
const transform = () => {
  const layer = document.body.querySelector<HTMLElement>('.fam-tree__layer')!
  const [x, y, k] = layer.style.transform.match(/-?[\d.]+/g)!.map(Number)
  return { x: x!, y: y!, k: k! }
}
/** A card's box on screen, through the layer's transform. */
const onScreen = (personId: string) => {
  const card = cardOf(personId)!
  const { x, y, k } = transform()
  const left = x + parseFloat(card.style.left) * k
  const top = y + parseFloat(card.style.top) * k
  return {
    left,
    top,
    right: left + parseFloat(card.style.width) * k,
    bottom: top + parseFloat(card.style.height) * k,
  }
}
/** Inside the canvas, clear of the toolbar, the docked panel and the bottom strip. */
const inFreeArea = (personId: string) => {
  const box = onScreen(personId)
  const panelOpen = !!panelFor()
  return (
    box.left >= 0 &&
    box.top >= 0 &&
    box.right <= WIDTH - (panelOpen ? 352 : 0) &&
    box.bottom <= HEIGHT
  )
}
/** The panel and the sheet take their place over a couple of frames. */
const frames = async () => {
  await new Promise((resolve) => setTimeout(resolve, 80))
  await flushPromises()
}

describe('the tree page’s search, camera and new tabs', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: Router
  let opened: ReturnType<typeof vi.fn>

  beforeEach(() => {
    document.body.innerHTML = ''
    irynaDrawn = false
    listed = []
    stored = { ...SETTINGS }
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(WIDTH)
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(HEIGHT)
    opened = vi.fn()
    vi.stubGlobal('open', opened)
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  async function open(focus = MYKOLA) {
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
    element.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ...init }))
    await flushPromises()
  }
  const canvas = () =>
    wrapper!.findComponent(TreeCanvas).vm as unknown as {
      centreOn: (personId: string, animate?: boolean) => void
    }
  /** Search for `people` and pick `personId` from the list. */
  async function search(people: string[]) {
    listed = people
    document.body.querySelector<HTMLElement>('button.fam-picker')!.click()
    await flushPromises()
    return [...document.body.querySelectorAll<HTMLElement>('.fam-picker__list .ik-row')]
  }
  const rowOf = (rows: HTMLElement[], personId: string) =>
    rows.find((row) => row.textContent?.includes(record(personId).display_name))!
  async function pick(rows: HTMLElement[], personId: string) {
    rowOf(rows, personId).querySelector<HTMLElement>('button')!.click()
    await flushPromises()
    await frames()
  }

  it('has one page heading naming whose tree it is, for screen readers', async () => {
    await open()
    const headings = [...document.body.querySelectorAll('h1')]
    expect(headings).toHaveLength(1)
    expect(headings[0]!.textContent).toMatch(/^Tree of Mykola /)
  })

  // A screen reader's «main» jumps to the tree, and the heading is in it.
  it('is the page’s one main landmark, holding the heading', async () => {
    await open()
    const main = document.body.querySelectorAll('main, [role="main"]')
    expect(main).toHaveLength(1)
    expect(main[0]!.querySelector('h1')?.textContent).toMatch(/^Tree of Mykola /)
  })

  it('«+N» at the edge shows one generation more, up to eight; past them it opens that person’s tree', async () => {
    stored = { ...stored, ancestors: 7 }
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const answer = await reply(input, init)
      const url = String(input instanceof Request ? input.url : input)
      if (new URL(url, 'https://x.test').pathname !== '/api/tree') return answer
      return Response.json({ ...(await answer.json()), up: stored.ancestors })
    })
    await open()
    const more = async () => {
      const request = { personId: FATHER, direction: 'up', extend: true }
      wrapper!.findComponent(TreeCanvas).vm.$emit('expand', request)
      await flushPromises()
    }
    await more()
    expect(stored.ancestors).toBe(8)
    expect(router.currentRoute.value.query.focus).toBe(MYKOLA)
    await more()
    expect(stored.ancestors).toBe(8)
    expect(router.currentRoute.value.query.focus).toBe(FATHER)
  })

  // A failed load showed its message and nothing to do about it.
  describe('a failed load', () => {
    it('offers «Try again», which draws the tree', async () => {
      failOnce(mocks.fetcher, '/tree')
      await open()
      expect(document.body.querySelector('button.fam-picker')).toBeNull()
      await tryAgain()
      const trigger = document.body.querySelector<HTMLElement>('button.fam-picker')
      expect(trigger?.getAttribute('aria-label')).toMatch(/^Focus: Mykola /)
    })

    it('offers «Try again» over a drawn tree when its reload fails, and draws the new one', async () => {
      await open()
      failOnce(mocks.fetcher, '/tree')
      await router.push(`/tree?focus=${OLHA}`)
      await flushPromises()
      expect(document.body.querySelector('button.fam-picker')).not.toBeNull()
      await tryAgain()
      const trigger = document.body.querySelector<HTMLElement>('button.fam-picker')
      expect(trigger?.getAttribute('aria-label')).toMatch(/^Focus: Olha /)
    })
  })

  describe('the search', () => {
    it('names the control by what it does', async () => {
      await open()
      const trigger = document.body.querySelector<HTMLElement>('button.fam-picker')!
      expect(trigger.getAttribute('aria-label')).toMatch(/^Focus: Mykola .*\. Find on tree$/)
    })

    it('selects a drawn person and keeps the focus and the address', async () => {
      await open()
      const loads = calls('/api/tree').length
      const rows = await search([OLHA, IRYNA])
      expect(rowOf(rows, OLHA).textContent).not.toContain('not on this view')
      expect(rowOf(rows, IRYNA).textContent).toContain('not on this view')
      await pick(rows, OLHA)
      expect(router.currentRoute.value.fullPath).toBe(`/tree?focus=${MYKOLA}`)
      expect(calls('/api/tree').length).toBe(loads)
      expect(panelFor()).toBe(`Selected: ${record(OLHA).display_name}`)
      expect(cardOf(OLHA)!.getAttribute('aria-pressed')).toBe('true')
      expect(cardOf(OLHA)!.classList).toContain('fam-node--pulse')
      expect(cardOf(MYKOLA)!.classList).toContain('fam-node--focus')
    })

    it('leaves the view alone when the card is already on screen', async () => {
      await open()
      // The panel is open on Petro, and Olha is in the middle of what it leaves free.
      await click(cardOf(PETRO)!)
      canvas().centreOn(OLHA, false)
      await frames()
      expect(inFreeArea(OLHA)).toBe(true)
      const before = transform()
      await pick(await search([OLHA]), OLHA)
      expect(transform()).toEqual(before)
    })

    it('pans just enough, without a zoom, when the card is off-screen', async () => {
      await open()
      canvas().centreOn(HRYHORII, false)
      await frames()
      expect(inFreeArea(ANDRII)).toBe(false)
      const before = transform()
      await pick(await search([ANDRII]), ANDRII)
      expect(router.currentRoute.value.fullPath).toBe(`/tree?focus=${MYKOLA}`)
      expect(transform().k).toBe(before.k)
      expect(inFreeArea(ANDRII)).toBe(true)
    })

    it('closes on Esc from its list, the focus back on its button and the selection kept', async () => {
      await open()
      await click(cardOf(PETRO)!)
      const rows = await search([OLHA, IRYNA])
      const trigger = document.body.querySelector<HTMLElement>('button.fam-picker')!
      expect(trigger.getAttribute('aria-expanded')).toBe('true')
      const row = rowOf(rows, OLHA).querySelector<HTMLElement>('button')!
      row.focus()
      row.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
      await flushPromises()
      expect(trigger.getAttribute('aria-expanded')).toBe('false')
      expect(document.body.querySelector('.fam-picker__panel')).toBeNull()
      expect(document.activeElement).toBe(trigger)
      expect(panelFor()).toBe(`Selected: ${record(PETRO).display_name}`)
    })

    // Placed while the list was still empty, the kit capped the panel at that height.
    it('places its panel again once the list arrives, so the panel fits it', async () => {
      await open()
      mocks.places = 0
      const rows = await search([OLHA, IRYNA])
      expect(rows.length).toBe(2)
      expect(mocks.places).toBeGreaterThan(0)
    })

    it('refocuses on someone the window does not draw', async () => {
      await open()
      await pick(await search([IRYNA]), IRYNA)
      expect(router.currentRoute.value.fullPath).toBe(`/tree?focus=${IRYNA}`)
      await flushPromises()
      expect(cardOf(IRYNA)!.classList).toContain('fam-node--focus')
      // A refocus still frames the new focus.
      expect(inFreeArea(IRYNA)).toBe(true)
    })
  })

  describe('the camera after a save', () => {
    it('keeps the edited card where it is, far from the focus', async () => {
      await open()
      await click(cardOf(HRYHORII)!)
      canvas().centreOn(HRYHORII, false)
      await frames()
      // The focus is off-screen: before the fix the reload jumped back to it.
      expect(inFreeArea(MYKOLA)).toBe(false)
      const before = onScreen(HRYHORII)
      const loads = calls('/api/tree').length
      wrapper!.findComponent(EditPersonDrawer).vm.$emit('saved', full(HRYHORII))
      await flushPromises()
      await frames()
      expect(calls('/api/tree').length).toBe(loads + 1)
      const after = onScreen(HRYHORII)
      expect(after.left).toBeCloseTo(before.left, 3)
      expect(after.top).toBeCloseTo(before.top, 3)
      expect(panelFor()).toBe(`Selected: ${record(HRYHORII).display_name}`)
    })

    // With the panel on the focus (as the page opens), a save while the member looks elsewhere does
    // not centre on the focus because it is off-screen: the view stays.
    it('does not jump to the focus because it is off-screen', async () => {
      await open()
      expect(panelFor()).toBe(`Selected: ${record(MYKOLA).display_name}`)
      canvas().centreOn(HRYHORII, false)
      await frames()
      expect(inFreeArea(MYKOLA)).toBe(false)
      const before = onScreen(HRYHORII)
      wrapper!.findComponent(EditPersonDrawer).vm.$emit('saved', full(HRYHORII))
      await flushPromises()
      await frames()
      const after = onScreen(HRYHORII)
      expect(after.left).toBeCloseTo(before.left, 3)
      expect(after.top).toBeCloseTo(before.top, 3)
    })

    // A setting that lays the same tree out again (newer generations on top) keeps the selected
    // card in place, not the focus.
    it('keeps the selected card in place when a setting turns the tree over', async () => {
      await open()
      await click(cardOf(ANDRII)!)
      canvas().centreOn(ANDRII, false)
      await frames()
      const before = onScreen(ANDRII)
      const focusBefore = onScreen(MYKOLA)
      await useTreeSettingsStore().update({ newer_on_top: true })
      await flushPromises()
      await frames()
      // The tree did turn over around the focus: Mykola moved on screen, Andrii did not.
      expect(onScreen(MYKOLA).top).not.toBeCloseTo(focusBefore.top, 0)
      const after = onScreen(ANDRII)
      expect(after.left).toBeCloseTo(before.left, 3)
      expect(after.top).toBeCloseTo(before.top, 3)
    })

    // The card selected when the save lands is the one kept in place, not the focus: adding Iryna
    // moves the cards around her, and Andrii (selected, far from the focus) stays where he was.
    it('keeps the selected card in place when an add moves the cards around it', async () => {
      await open()
      await click(cardOf(ANDRII)!)
      canvas().centreOn(ANDRII, false)
      await frames()
      const before = onScreen(ANDRII)
      irynaDrawn = true
      wrapper!.findComponent(AddPersonDrawer).vm.$emit('saved', record(IRYNA))
      await flushPromises()
      await frames()
      expect(panelFor()).toBe(`Selected: ${record(IRYNA).display_name}`)
      const after = onScreen(ANDRII)
      expect(after.left).toBeCloseTo(before.left, 3)
      expect(after.top).toBeCloseTo(before.top, 3)
    })

    it('keeps the selected card in place when an edit reloads a different window', async () => {
      await open()
      await click(cardOf(ANDRII)!)
      canvas().centreOn(ANDRII, false)
      await frames()
      const before = onScreen(ANDRII)
      irynaDrawn = true
      wrapper!.findComponent(EditPersonDrawer).vm.$emit('saved', full(ANDRII))
      await flushPromises()
      await frames()
      expect(panelFor()).toBe(`Selected: ${record(ANDRII).display_name}`)
      const after = onScreen(ANDRII)
      expect(after.left).toBeCloseTo(before.left, 3)
      expect(after.top).toBeCloseTo(before.top, 3)
    })

    it('selects and reveals a person just added, at the same zoom', async () => {
      await open()
      await click(cardOf(PETRO)!)
      canvas().centreOn(HRYHORII, false)
      await frames()
      const before = transform()
      irynaDrawn = true
      wrapper!.findComponent(AddPersonDrawer).vm.$emit('saved', record(IRYNA))
      await flushPromises()
      await frames()
      expect(panelFor()).toBe(`Selected: ${record(IRYNA).display_name}`)
      expect(transform().k).toBe(before.k)
      expect(inFreeArea(IRYNA)).toBe(true)
    })
  })

  describe('a card in a new tab', () => {
    it('opens the profile on a Ctrl+click and keeps the selection', async () => {
      await open()
      await click(cardOf(OLHA)!, { ctrlKey: true })
      expect(opened).toHaveBeenCalledWith(`/people/${OLHA}`, '_blank', 'noopener')
      expect(panelFor()).toBe(`Selected: ${record(MYKOLA).display_name}`)
    })

    it('opens the profile on a middle click', async () => {
      await open()
      cardOf(OLHA)!.dispatchEvent(
        new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }),
      )
      await flushPromises()
      expect(opened).toHaveBeenCalledWith(`/people/${OLHA}`, '_blank', 'noopener')
    })

    it('on a Mac opens it on a Cmd+click and leaves Ctrl+click alone', async () => {
      vi.spyOn(navigator, 'platform', 'get').mockReturnValue('MacIntel')
      await open()
      await click(cardOf(OLHA)!, { ctrlKey: true })
      expect(opened).not.toHaveBeenCalled()
      await click(cardOf(PETRO)!, { metaKey: true })
      expect(opened).toHaveBeenCalledWith(`/people/${PETRO}`, '_blank', 'noopener')
    })

    it('still selects on a plain click', async () => {
      await open()
      await click(cardOf(OLHA)!)
      expect(opened).not.toHaveBeenCalled()
      expect(panelFor()).toBe(`Selected: ${record(OLHA).display_name}`)
    })

    it('makes the panel’s relatives links that select on a plain click', async () => {
      await open()
      const link = document.body.querySelector<HTMLAnchorElement>(
        `aside.fam-panel .ik-row a[href="/people/${FATHER}"]`,
      )!
      expect(link).toBeTruthy()
      // A Ctrl+click is the browser's (a new tab): the page and the selection stay.
      const modified = new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true })
      link.dispatchEvent(modified)
      await flushPromises()
      expect(modified.defaultPrevented).toBe(false)
      expect(panelFor()).toBe(`Selected: ${record(MYKOLA).display_name}`)
      // A plain click selects him on the tree and stays on it.
      await click(link)
      expect(router.currentRoute.value.fullPath).toBe(`/tree?focus=${MYKOLA}`)
      expect(panelFor()).toBe(`Selected: ${record(FATHER).display_name}`)
    })

    it('makes the panel’s Open profile a link to the profile', async () => {
      await open()
      const link = [...document.body.querySelectorAll<HTMLAnchorElement>('aside.fam-panel a')].find(
        (a) => a.textContent?.trim() === 'Open profile',
      )
      expect(link?.getAttribute('href')).toBe(`/people/${MYKOLA}`)
    })
  })
})
