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

import type { Tree, TreePath } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import MiniDiagram from '../../src/components/MiniDiagram.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'
import { signInAs } from '../support/signIn'

// Relation and distance on the tree page's cards, the person panel's relation line (it shows
// and hides the path),
// and the path between two people drawn on the tree (#39, #40).

const id = (given: string, generation: number) =>
  mykola.people.find((p) => p.given === given && p.generation === generation)!.id
const ANDRII = id('Andrii', 2)
const PETRO = id('Petro', 1)
const MYKOLA = id('Mykola', 0)
const OLD_PETRO = id('Petro', -1)
const HRYHORII = id('Hryhorii', -2)
const IRYNA = id('Iryna', 2)
const OLHA = id('Olha', 1)
const LIUDMYLA = id('Liudmyla', 1)
const LIDIIA = id('Lidiia', 0)
const STEPAN = id('Stepan', -1)
const HANNA = id('Hanna', 0)
const NATALIA = id('Natalia', 1)
const OKSANA = id('Oksana', 2)
/** The child's birth family. */
const familyOf = (child: string) =>
  mykola.families.find((f) => f.children.some((c) => c.person_id === child))!.id

/** How each person is related to Andrii, the Home person, whom the tree opens on (the rest:
 * not connected). */
const KINSHIP: Record<string, { name: string; coefficient: string | null; blood: boolean }> = {
  [PETRO]: { name: 'father', coefficient: '1/2', blood: true },
  [MYKOLA]: { name: 'grandfather', coefficient: '1/4', blood: true },
  [OLHA]: { name: 'aunt', coefficient: '1/4', blood: true },
  [HRYHORII]: { name: 'great-great-grandfather', coefficient: '1/16', blood: true },
  [LIUDMYLA]: { name: 'relative by marriage', coefficient: null, blood: false },
  [LIDIIA]: { name: 'half great-aunt', coefficient: '1/16', blood: true },
  [OKSANA]: { name: 'sister', coefficient: '1/2', blood: true },
  [IRYNA]: { name: 'half-sister', coefficient: '1/4', blood: true },
}

/** How each person is related to Oksana, Andrii's sister, when the tree is centred on her. */
const FROM_OKSANA: typeof KINSHIP = {
  [ANDRII]: { name: 'brother', coefficient: '1/2', blood: true },
  [PETRO]: { name: 'father', coefficient: '1/2', blood: true },
  [MYKOLA]: { name: 'grandfather', coefficient: '1/4', blood: true },
  [OLHA]: { name: 'aunt', coefficient: '1/4', blood: true },
  [IRYNA]: { name: 'half-sister', coefficient: '1/4', blood: true },
}
const FROM: Record<string, typeof KINSHIP> = { [ANDRII]: KINSHIP, [OKSANA]: FROM_OKSANA }

interface Scene {
  homeId: string | null
  /** Who the tree draws, by focus. */
  drawn: (focus: string) => string[] | null
  /** Whose record has two families of their own. */
  twoFamilies?: string
}
let scene: Scene
function tree(focus: string | null): Tree {
  const focusId = focus ?? mykola.focus_id
  const only = scene.drawn(focusId)
  return {
    ...mykola,
    focus_id: focusId,
    mode: 'blood',
    up: null,
    down: null,
    total: mykola.people.length,
    home_id: scene.homeId,
    // Relations are counted from the person in the centre.
    anchor_id: focusId,
    families: mykola.families.map((family) => ({
      ...family,
      children: family.children.filter((child) => !only || only.includes(child.person_id)),
    })),
    people: mykola.people
      .filter((person) => !only || only.includes(person.id))
      .map((person) => ({
        ...person,
        city: null,
        kinship: FROM[focusId]?.[person.id] ?? null,
      })),
  } as unknown as Tree
}

/** The chains the path endpoint knows, by "from>to". */
const parentLinks = (ids: string[]) =>
  ids.slice(1).map((to, i) => ({
    from_id: ids[i]!,
    to_id: to,
    kind: 'parent' as const,
    family_id: familyOf(ids[i]!),
  }))
const PATHS: Record<string, TreePath> = {
  [`${ANDRII}>${HRYHORII}`]: {
    kinship: KINSHIP[HRYHORII]!,
    people: [ANDRII, PETRO, MYKOLA, OLD_PETRO, HRYHORII],
    links: parentLinks([ANDRII, PETRO, MYKOLA, OLD_PETRO, HRYHORII]),
    turn_partners: [],
  },
  [`${ANDRII}>${OLHA}`]: {
    kinship: KINSHIP[OLHA]!,
    people: [ANDRII, PETRO, MYKOLA, OLHA],
    links: [
      ...parentLinks([ANDRII, PETRO, MYKOLA]),
      { from_id: MYKOLA, to_id: OLHA, kind: 'child', family_id: familyOf(OLHA) },
    ],
    // Petro and Olha are Mykola and Hanna's children.
    turn_partners: [HANNA],
  },
  [`${IRYNA}>${OLHA}`]: {
    kinship: { name: 'aunt', coefficient: '1/4', blood: true },
    people: [IRYNA, PETRO, MYKOLA, OLHA],
    links: [
      ...parentLinks([IRYNA, PETRO, MYKOLA]),
      { from_id: MYKOLA, to_id: OLHA, kind: 'child', family_id: familyOf(OLHA) },
    ],
    // Petro and Olha are Mykola and Hanna's children.
    turn_partners: [HANNA],
  },
  [`${OKSANA}>${OLHA}`]: {
    kinship: FROM_OKSANA[OLHA]!,
    people: [OKSANA, PETRO, MYKOLA, OLHA],
    links: [
      ...parentLinks([OKSANA, PETRO, MYKOLA]),
      { from_id: MYKOLA, to_id: OLHA, kind: 'child', family_id: familyOf(OLHA) },
    ],
    turn_partners: [HANNA],
  },
  [`${IRYNA}>${STEPAN}`]: { kinship: null, people: [], links: [], turn_partners: [] },
  [`${OLHA}>${IRYNA}`]: {
    kinship: { name: 'niece', coefficient: '1/4', blood: true },
    people: [OLHA, MYKOLA, PETRO, IRYNA],
    links: [
      { from_id: OLHA, to_id: MYKOLA, kind: 'parent', family_id: familyOf(OLHA) },
      { from_id: MYKOLA, to_id: PETRO, kind: 'child', family_id: familyOf(PETRO) },
      { from_id: PETRO, to_id: IRYNA, kind: 'child', family_id: familyOf(IRYNA) },
    ],
    turn_partners: [HANNA],
  },
  // Oksana is Andrii's full sister (Petro and Natalia); Iryna his half-sister (Petro and Liudmyla).
  [`${ANDRII}>${OKSANA}`]: {
    kinship: { name: 'sister', coefficient: '1/2', blood: true },
    people: [ANDRII, PETRO, OKSANA],
    links: [
      { from_id: ANDRII, to_id: PETRO, kind: 'parent', family_id: familyOf(ANDRII) },
      { from_id: PETRO, to_id: OKSANA, kind: 'child', family_id: familyOf(OKSANA) },
    ],
    turn_partners: [NATALIA],
  },
  [`${ANDRII}>${IRYNA}`]: {
    kinship: { name: 'half-sister', coefficient: '1/4', blood: true },
    people: [ANDRII, PETRO, IRYNA],
    links: [
      { from_id: ANDRII, to_id: PETRO, kind: 'parent', family_id: familyOf(ANDRII) },
      { from_id: PETRO, to_id: IRYNA, kind: 'child', family_id: familyOf(IRYNA) },
    ],
    turn_partners: [],
  },
}

const SETTINGS = {
  mode: 'blood',
  newer_on_top: true,
  family_sides: false,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: true,
  generation_labels: true,
}
let stored: typeof SETTINGS & Record<string, unknown>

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
    const found = PATHS[`${url.searchParams.get('from')}>${url.searchParams.get('to')}`]
    return found ? Response.json(found) : Response.json({ detail: 'no' }, { status: 404 })
  }
  const person = url.pathname.match(/^\/api\/people\/([0-9a-f-]{36})$/)?.[1]
  if (person) {
    const p = mykola.people.find((entry) => entry.id === person)!
    // Two families of their own, so the panel offers "Edit family…" as a menu.
    const own = (family_id: string) => ({ family_id, partner: null, kind: 'married', children: [] })
    const families = person === scene.twoFamilies ? [own('f-1'), own('f-2')] : []
    return Response.json({
      ...p,
      events: [],
      conflicts: [],
      relatives: { step_parents: [], parents: [], families, siblings: [] },
      media: [],
      places: [],
      sources: [],
      // Research mode's suggestions read these.
      missing_parents: { family_id: null, missing: 0, father: false, mother: false },
    })
  }
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const cards = () => [
  ...document.body.querySelectorAll<HTMLElement>('button.fam-node:not(.fam-node--ref)'),
]
/** A person's card: the label starts with their full name and lifespan. */
const cardOf = (personId: string) => {
  const p = mykola.people.find((entry) => entry.id === personId)!
  return cards().find((card) =>
    card.getAttribute('aria-label')?.startsWith(`${p.display_name}, ${p.lifespan}`),
  )!
}
const kinLine = (personId: string) =>
  cardOf(personId).querySelector('.fam-node__kin')?.textContent?.trim() ?? null
const lit = () =>
  cards()
    .filter((card) => !card.classList.contains('fam-node--dim'))
    .map((card) => card.getAttribute('aria-label')!.split(',')[0])
    .sort()
const names = (...ids: string[]) =>
  ids.map((personId) => mykola.people.find((p) => p.id === personId)!.display_name).sort()
/** Whether the lit path's wire ends on a person's card (by the card's placed box). */
const wireReaches = (personId: string) => {
  const d = document.body.querySelector('.fam-tree__wires--lit path')?.getAttribute('d') ?? ''
  const style = cardOf(personId).style
  const [x, y, w, h] = [style.left, style.top, style.width, style.height].map(parseFloat)
  const points = [...d.matchAll(/[ML](-?[\d.]+) (-?[\d.]+)/g)].map((m) => [+m[1]!, +m[2]!])
  return points.some(
    ([px, py]) =>
      px! >= x! - 0.5 && px! <= x! + w! + 0.5 && py! >= y! - 0.5 && py! <= y! + h! + 0.5,
  )
}
const banner = () => document.body.querySelector('[role="status"].tree-path-banner')
const anchorBanner = () => document.body.querySelector('.tree-anchor-banner')
/** The banner as it reads (its parts are spaced by the layout, not by the text). */
const anchorText = () =>
  anchorBanner()
    ?.textContent?.replace(/\s*·\s*/g, ' · ')
    .replace(/\s+/g, ' ')
    .trim() ?? null
/** The chain as it reads: "You → Petro (father) → …". */
const chain = () => {
  const list = document.body.querySelector('.fam-path__chain')
  if (!list) return null
  return [...list.querySelectorAll('.fam-path__step')]
    .map((step) => step.textContent!.replace('→', '').replace(/\s+/g, ' ').trim())
    .join(' → ')
}
const button = (text: string) =>
  [...document.body.querySelectorAll<HTMLElement>('button')].find(
    (b) => b.textContent?.trim() === text,
  )
const panelLine = () => document.body.querySelector('.fam-panel__kin')?.textContent?.trim() ?? null
/** The panel's toggle that shows and hides the path, by what its name says it does. */
const pathToggle = () =>
  [...document.body.querySelectorAll<HTMLElement>('.fam-panel button')].find((b) =>
    b.getAttribute('aria-label')?.endsWith(', show path'),
  )

describe('the path on the tree page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: Router

  beforeEach(() => {
    document.body.innerHTML = ''
    stored = { ...SETTINGS }
    scene = { homeId: ANDRII, drawn: () => null }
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

  async function open(focus = ANDRII) {
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/tree', component: TreeView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
        { path: '/', component: { template: '<p>dashboard</p>' } },
      ],
    })
    await router.push(`/tree?focus=${focus}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }
  async function select(personId: string, init: MouseEventInit = {}) {
    cardOf(personId).dispatchEvent(new MouseEvent('click', { bubbles: true, ...init }))
    await flushPromises()
  }
  async function showPath() {
    pathToggle()!.click()
    await flushPromises()
  }

  it('shows the relation and the distance on cards, each by its own toggle', async () => {
    stored = { ...stored, card_fields: ['relation', 'distance'] }
    await open()
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather · 1/16')
    expect(kinLine(LIUDMYLA)).toBe('relative by marriage')
    // The Home person and someone not connected keep the line, empty.
    expect(kinLine(ANDRII)).toBe('')
    expect(kinLine(STEPAN)).toBe('')
    expect(cardOf(HRYHORII).getAttribute('aria-label')).toContain('great-great-grandfather · 1/16')

    stored = { ...stored, card_fields: ['distance'] }
    wrapper!.unmount()
    setActivePinia(createPinia())
    await open()
    expect(kinLine(HRYHORII)).toBe('1/16')
    expect(kinLine(LIUDMYLA)).toBe('')

    stored = { ...stored, card_fields: ['relation'] }
    wrapper!.unmount()
    setActivePinia(createPinia())
    await open()
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather')

    stored = { ...stored, card_fields: ['patronymic'] }
    wrapper!.unmount()
    setActivePinia(createPinia())
    await open()
    expect(cardOf(HRYHORII).querySelector('.fam-node__kin')).toBeNull()
  })

  it('saves the Relation and Distance toggles', async () => {
    await open()
    button('View')!.click()
    await flushPromises()
    const toggle = (label: string) =>
      [...document.body.querySelectorAll('.ik-toggle-field')]
        .find((field) => field.querySelector('.ik-toggle-field__label')?.textContent === label)!
        .querySelector<HTMLElement>('[role="switch"]')!
    toggle('Relation').click()
    await flushPromises()
    toggle('Distance').click()
    await flushPromises()
    expect(stored.card_fields).toEqual(['patronymic', 'relation', 'distance'])
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather · 1/16')
    // With a Home person there is no hint to choose one.
    expect(document.body.textContent).not.toContain('Choose your home person')
  })

  it('counts relations from the centre when there is no home person, and offers to choose one', async () => {
    scene.homeId = null
    stored = { ...stored, card_fields: ['relation', 'distance'] }
    await open()
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather · 1/16')
    await select(HRYHORII)
    expect(panelLine()).toBe('Andrii’s great-great-grandfather · 1/16')
    // The banner names the centre; there is nobody to go back to.
    expect(anchorText()).toBe('Relations from Andrii')
    expect(button('Back to you')).toBeUndefined()
    button('View')!.click()
    await flushPromises()
    expect(document.body.textContent).toContain(
      'Relation and distance are counted from the person in the centre.',
    )
    const link = [...document.body.querySelectorAll('a')].find(
      (a) => a.textContent?.trim() === 'Choose your home person',
    )!
    expect(link.getAttribute('href')).toBe('/')
  })

  it('makes the relation line the path’s toggle, only for a relative', async () => {
    await open()
    await select(HRYHORII)
    expect(panelLine()).toBe('Your great-great-grandfather · 1/16')
    // The line itself is the one control: no separate "Show path" button. A pressed toggle keeps
    // its name; aria-pressed says whether the path is drawn, the tooltip what a press does now.
    const line = pathToggle()!
    expect(line.textContent?.trim()).toBe('Your great-great-grandfather · 1/16')
    expect(line.getAttribute('aria-label')).toBe('Your great-great-grandfather · 1/16, show path')
    expect(line.getAttribute('aria-pressed')).toBe('false')
    expect(line.getAttribute('title')).toBe('Your great-great-grandfather · 1/16, show path')
    expect(button('Show path')).toBeUndefined()
    line.click()
    await flushPromises()
    expect(banner()).toBeTruthy()
    const pressed = pathToggle()!
    expect(pressed.getAttribute('aria-label')).toBe(
      'Your great-great-grandfather · 1/16, show path',
    )
    expect(pressed.getAttribute('aria-pressed')).toBe('true')
    expect(pressed.getAttribute('title')).toBe('Your great-great-grandfather · 1/16, hide path')
    // Pressing it again takes the path away.
    pressed.click()
    await flushPromises()
    expect(banner()).toBeNull()
    expect(pathToggle()!.getAttribute('aria-pressed')).toBe('false')
    await select(LIUDMYLA)
    expect(panelLine()).toBe('Your relative by marriage')
    expect(pathToggle()).toBeTruthy()
    // Not connected, and your own panel: neither the line nor the action.
    await select(STEPAN)
    expect(panelLine()).toBeNull()
    expect(pathToggle()).toBeUndefined()
    await select(ANDRII)
    expect(panelLine()).toBeNull()
    expect(pathToggle()).toBeUndefined()
  })

  it('counts cards, the panel line and its path from the person in the centre', async () => {
    stored = { ...stored, card_fields: ['relation', 'distance'] }
    await open(OKSANA)
    expect(kinLine(ANDRII)).toBe('brother · 1/2')
    expect(kinLine(OLHA)).toBe('aunt · 1/4')
    // The centre's own card and panel have no relation line.
    expect(kinLine(OKSANA)).toBe('')
    expect(panelLine()).toBeNull()
    // The "You" chip stays on the Home person.
    expect(cardOf(ANDRII).querySelector('.fam-node__you')?.textContent).toBe('You')
    expect(cardOf(OKSANA).querySelector('.fam-node__you')).toBeNull()

    await select(OLHA)
    expect(panelLine()).toBe('Oksana’s aunt · 1/4')
    await showPath()
    expect(calls('/api/tree/path').map((url) => url.search)).toEqual([
      `?from=${OKSANA}&to=${OLHA}&relation_language=en`,
    ])
    expect(banner()?.textContent?.trim()).toBe('Olha is Oksana’s aunt · 1/4')
    expect(chain()).toMatch(/^Oksana → /)
    expect(chain()).not.toContain('You')
    expect(lit()).toEqual(names(OKSANA, PETRO, MYKOLA, HANNA, OLHA))
    // Pressing the line again hides the path drawn from the centre.
    expect(pathToggle()!.getAttribute('aria-pressed')).toBe('true')
    await showPath()
    expect(banner()).toBeNull()
  })

  it('names the centre in a banner while it is not you, and goes back to you from it', async () => {
    await open()
    expect(anchorBanner()).toBeNull()
    wrapper!.unmount()
    setActivePinia(createPinia())
    await open(OKSANA)
    expect(anchorText()).toBe('Relations from Oksana · Back to you')
    expect(anchorBanner()?.querySelector('[title]')?.getAttribute('title')).toBe(
      'Relations from Oksana Kovalenko',
    )
    button('Back to you')!.click()
    await flushPromises()
    expect(router.currentRoute.value.query.focus).toBe(ANDRII)
    expect(anchorBanner()).toBeNull()
    await select(OLHA)
    expect(panelLine()).toBe('Your aunt · 1/4')
  })

  it('reads a Ukrainian relation alone, without the centre’s name', async () => {
    // This scene's server names relations in English whatever the language asked for.
    stored = { ...stored, relation_language: 'uk' }
    await open(OKSANA)
    await select(OLHA)
    expect(panelLine()).toBe('Aunt · 1/4')
  })

  it('draws the path from you: the lit cards are the chain, the rest dim', async () => {
    await open()
    expect(document.body.querySelector('.fam-node--dim')).toBeNull()
    await select(HRYHORII)
    await showPath()
    expect(calls('/api/tree/path').map((url) => url.search)).toEqual([
      `?from=${ANDRII}&to=${HRYHORII}&relation_language=en`,
    ])
    expect(lit()).toEqual(names(ANDRII, PETRO, MYKOLA, OLD_PETRO, HRYHORII))
    expect(cards().filter((card) => card.classList.contains('fam-node--dim'))).toHaveLength(
      mykola.people.length - 5,
    )
    expect(
      document.body.querySelector('.fam-tree__wires--lit path')?.getAttribute('d'),
    ).toBeTruthy()
    expect(banner()?.textContent?.trim()).toBe('Hryhorii is your great-great-grandfather · 1/16')
    expect(chain()).toBe(
      'You → Petro (father) → Mykola (grandfather) → Petro (great-grandfather) → ' +
        'Hryhorii (great-great-grandfather)',
    )
    // A name in the chain selects that person.
    ;[...document.body.querySelectorAll<HTMLElement>('.fam-path__name')]
      .find((name) => name.textContent === 'Mykola')!
      .click()
    await flushPromises()
    expect(cardOf(MYKOLA).getAttribute('aria-pressed')).toBe('true')
  })

  it('clears the path with Esc, the close button, a click on the empty canvas or the pressed line', async () => {
    await open()
    await select(HRYHORII)
    const clears: (() => void)[] = [
      () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })),
      () => document.body.querySelector<HTMLElement>('[aria-label="Clear the path"]')!.click(),
      () => document.body.querySelector<HTMLElement>('.fam-tree')!.click(),
      () => pathToggle()!.click(),
    ]
    for (const clear of clears) {
      await showPath()
      expect(banner()).toBeTruthy()
      expect(document.body.querySelector('.fam-node--dim')).toBeTruthy()
      clear()
      await flushPromises()
      expect(banner()).toBeNull()
      expect(document.body.querySelector('.fam-node--dim')).toBeNull()
      expect(chain()).toBeNull()
    }
  })

  it('lets Esc close the View popover first and clear the path on the next press', async () => {
    await open()
    await select(HRYHORII)
    await showPath()
    const view = button('View')!
    // A click focuses the button in a browser; happy-dom's does not.
    view.focus()
    view.click()
    await flushPromises()
    expect(view.getAttribute('aria-expanded')).toBe('true')
    // The open window has the focus (its ×): Esc is pressed there.
    expect(document.activeElement?.closest('[role="dialog"]')).toBeTruthy()
    document.activeElement!.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }),
    )
    await flushPromises()
    expect(view.getAttribute('aria-expanded')).toBe('false')
    expect(document.activeElement).toBe(view)
    expect(banner()).toBeTruthy()
    view.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(banner()).toBeNull()
  })

  it('lets Esc close the panel’s Edit family menu first, then clear the path', async () => {
    scene.twoFamilies = HRYHORII
    await open()
    await select(HRYHORII)
    await showPath()
    // The panel edits in research mode.
    document.body.querySelector<HTMLElement>('[aria-label="Research & edit"]')!.click()
    await flushPromises()
    const trigger = button('Edit family…')!
    trigger.click()
    await flushPromises()
    expect(trigger.getAttribute('aria-expanded')).toBe('true')
    trigger.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(banner()).toBeTruthy()
    trigger.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(banner()).toBeNull()
  })

  it('lets Esc clear the path after the menu’s person is left with the menu open', async () => {
    scene.twoFamilies = HRYHORII
    await open()
    await select(HRYHORII)
    await showPath()
    // The panel edits in research mode.
    document.body.querySelector<HTMLElement>('[aria-label="Research & edit"]')!.click()
    await flushPromises()
    button('Edit family…')!.click()
    await flushPromises()
    expect(button('Edit family…')!.getAttribute('aria-expanded')).toBe('true')
    // A keyboard activation in the chain: a click without a mousedown, so the menu stays open
    // until the panel switches to Mykola, who has no family menu.
    ;[...document.body.querySelectorAll<HTMLElement>('.fam-path__name')]
      .find((name) => name.textContent === 'Mykola')!
      .click()
    await flushPromises()
    expect(button('Edit family…')).toBeUndefined()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(banner()).toBeNull()
  })

  it('draws the path between the selected card and a shift-clicked one', async () => {
    await open()
    await select(IRYNA)
    await select(OLHA, { shiftKey: true })
    expect(calls('/api/tree/path').map((url) => url.search)).toEqual([
      `?from=${IRYNA}&to=${OLHA}&relation_language=en`,
    ])
    expect(banner()?.textContent?.trim()).toBe('Olha is Iryna’s aunt · 1/4')
    // The chain turns at Mykola and Hanna, Petro's and Olha's parents: one step, both lit.
    expect(chain()).toBe(
      'Iryna → Petro (father) → Mykola & Hanna (grandparents) → Olha (their daughter)',
    )
    expect(lit()).toEqual(names(IRYNA, PETRO, MYKOLA, HANNA, OLHA))
    // The shift-clicked card is the selection now.
    expect(cardOf(OLHA).getAttribute('aria-pressed')).toBe('true')
    // Shift+click on the selected card itself only selects it.
    await select(OLHA, { shiftKey: true })
    expect(calls('/api/tree/path')).toHaveLength(1)
  })

  it('reads the step after you as yours', async () => {
    // Petro is the member's Home person here.
    scene.homeId = PETRO
    await open()
    await select(OLHA)
    await select(IRYNA, { shiftKey: true })
    expect(chain()).toBe(
      'Olha → Mykola & Hanna (parents) → You (their son) → Iryna (your daughter)',
    )
    expect(banner()?.textContent?.trim()).toBe('Iryna is Olha’s niece · 1/4')
  })

  it('lights both parents of full siblings and only the shared one of half siblings', async () => {
    await open()
    await select(OKSANA)
    await showPath()
    expect(chain()).toBe('You → Petro & Natalia (parents) → Oksana (their daughter)')
    expect(lit()).toEqual(names(ANDRII, PETRO, NATALIA, OKSANA))
    // The couple's line is in the path's wire: it reaches her card too.
    expect(wireReaches(NATALIA)).toBe(true)
    // The partner's name selects her like any step.
    ;[...document.body.querySelectorAll<HTMLElement>('.fam-path__name')]
      .find((name) => name.textContent === 'Natalia')!
      .click()
    await flushPromises()
    expect(cardOf(NATALIA).getAttribute('aria-pressed')).toBe('true')

    await select(IRYNA)
    await showPath()
    expect(chain()).toBe('You → Petro (father) → Iryna (his daughter)')
    expect(lit()).toEqual(names(ANDRII, PETRO, IRYNA))
    expect(wireReaches(NATALIA)).toBe(false)
    expect(wireReaches(LIUDMYLA)).toBe(false)
    expect(wireReaches(IRYNA)).toBe(true)
  })

  it('links a turn partner the tree does not draw to their page', async () => {
    scene.drawn = () => mykola.people.map((p) => p.id).filter((x) => x !== HANNA)
    await open(MYKOLA)
    await select(IRYNA)
    await select(OLHA, { shiftKey: true })
    expect(chain()).toBe(
      'Iryna → Petro (father) → Mykola & Hanna (grandparents) → Olha (their daughter)',
    )
    const away = document.body.querySelector<HTMLAnchorElement>('a.fam-path__name--away')!
    expect(away.textContent?.trim()).toBe('Hanna')
    expect(away.getAttribute('href')).toBe(`/people/${HANNA}`)
    // Mykola, the chain's top, is the focus already.
    expect(document.body.textContent).toContain('Part of the path is outside this view.')
    expect(lit()).toEqual(names(IRYNA, PETRO, MYKOLA, OLHA))
  })

  it('says when two people are not related through recorded links', async () => {
    await open()
    await select(IRYNA)
    await select(STEPAN, { shiftKey: true })
    expect(banner()?.textContent?.trim()).toBe('Not related through recorded links')
    expect(lit()).toEqual(names(IRYNA, STEPAN))
    expect(document.body.querySelector('.fam-tree__wires--lit')).toBeNull()
  })

  /** A window that stops at Mykola's children: Andrii (you) and his sister are not drawn. */
  const withoutYou = mykola.people
    .map((p) => p.id)
    .filter((x) => x !== ANDRII && x !== id('Oksana', 2))

  it('lists people off the tree with links to their pages, and “Show on tree” draws the path', async () => {
    scene.drawn = (focus) => (focus === MYKOLA ? withoutYou : null)
    await open()
    await select(HRYHORII)
    await showPath()
    // The path stays through a refocus on someone whose window leaves you out.
    await select(MYKOLA)
    button('Centre here')!.click()
    await flushPromises()
    expect(chain()).toBe(
      'You → Petro (father) → Mykola (grandfather) → Petro (great-grandfather) → ' +
        'Hryhorii (great-great-grandfather)',
    )
    const away = document.body.querySelector<HTMLAnchorElement>('a.fam-path__name--away')!
    expect(away.textContent?.trim()).toBe('You')
    expect(away.getAttribute('href')).toBe(`/people/${ANDRII}`)
    expect(document.body.querySelectorAll('a.fam-path__name--away')).toHaveLength(1)
    expect(document.body.textContent).toContain('1 person on this path is not on the tree view.')
    expect(lit()).toEqual(names(PETRO, MYKOLA, OLD_PETRO, HRYHORII))

    button('Show on tree')!.click()
    await flushPromises()
    // Refocused on the chain's top person, whose window holds the whole chain.
    expect(router.currentRoute.value.query.focus).toBe(HRYHORII)
    expect(lit()).toEqual(names(ANDRII, PETRO, MYKOLA, OLD_PETRO, HRYHORII))
    expect(document.body.querySelector('a.fam-path__name--away')).toBeNull()
    expect(button('Show on tree')).toBeUndefined()
    expect(banner()?.textContent?.trim()).toBe('Hryhorii is your great-great-grandfather · 1/16')
  })

  it('says part of the path is outside the view when the top person’s window lacks it', async () => {
    scene.drawn = (focus) => (focus === ANDRII ? null : withoutYou)
    await open()
    await select(HRYHORII)
    await showPath()
    await select(MYKOLA)
    button('Centre here')!.click()
    await flushPromises()
    button('Show on tree')!.click()
    await flushPromises()
    expect(router.currentRoute.value.query.focus).toBe(HRYHORII)
    expect(document.body.textContent).toContain('Part of the path is outside this view.')
    expect(button('Show on tree')).toBeUndefined()
    expect(document.body.querySelector('a.fam-path__name--away')?.textContent?.trim()).toBe('You')
  })
})

describe('the canvas’s shift+click', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ''
  })
  const look = { fields: ['patronymic'] as const, avatar: 'small' as const, style: 'side' as const }
  const base = () => ({ ...mykola, home_id: ANDRII }) as unknown as Tree

  it('asks for a path on a shift+click on any card but the selected one; a plain click selects', async () => {
    wrapper = mount(TreeCanvas, {
      props: { tree: base(), cards: look, selected: IRYNA },
      attachTo: document.body,
    })
    const shift = (personId: string) =>
      cardOf(personId).dispatchEvent(new MouseEvent('click', { bubbles: true, shiftKey: true }))
    shift(IRYNA)
    expect(wrapper.emitted('pathTo')).toBeUndefined()
    expect(wrapper.emitted('select')).toEqual([[IRYNA]])
    shift(OLHA)
    expect(wrapper.emitted('pathTo')).toEqual([[OLHA]])
    expect(wrapper.emitted('select')).toHaveLength(1)
    // Shift+Enter from the keyboard does the same.
    cardOf(PETRO).dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', shiftKey: true, bubbles: true }),
    )
    expect(wrapper.emitted('pathTo')).toEqual([[OLHA], [PETRO]])
    // With nothing selected (the panel closed) the page draws it from its own start.
    await wrapper.setProps({ selected: null })
    shift(IRYNA)
    expect(wrapper.emitted('pathTo')).toEqual([[OLHA], [PETRO], [IRYNA]])
  })

  it('lights only the emphasised people, and the mini diagram ignores an emphasis', async () => {
    const emphasis = { lit: new Set([IRYNA, PETRO]) }
    wrapper = mount(TreeCanvas, {
      props: { tree: base(), cards: look, emphasis },
      attachTo: document.body,
    })
    expect(lit()).toEqual(names(IRYNA, PETRO))
    await wrapper.setProps({ emphasis: null })
    expect(document.body.querySelector('.fam-node--dim')).toBeNull()
    wrapper.unmount()
    wrapper = mount(MiniDiagram, {
      props: { tree: base(), cards: look, emphasis },
      attachTo: document.body,
    })
    expect(document.body.querySelector('.fam-node--dim')).toBeNull()
  })
})
