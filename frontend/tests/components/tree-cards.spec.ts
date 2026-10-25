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

import type { Tree } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import MiniDiagram from '../../src/components/MiniDiagram.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import { MINI_DESKTOP_LAYOUT, MINI_LAYOUT } from '../../src/lib/treeLayout'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// The tree page's cards: View → Cards (lines, photo size, style) and the "You" chip on the
// member's Home person. The family diagram on a person's page keeps its plain card.

const idOf = (given: string) => mykola.people.find((person) => person.given === given)!.id
const CITIES: Record<string, string> = { Mykola: 'Poltava', Olha: 'Kyiv' }
/** The fixture as the API answers now: a city where one is known, the member's Home person. */
const tree = (homeId: string | null = idOf('Andrii')) =>
  ({
    ...mykola,
    mode: 'blood',
    total: mykola.people.length,
    home_id: homeId,
    people: mykola.people.map((person) => ({
      ...person,
      city: CITIES[person.given!]
        ? { name: CITIES[person.given!], place_id: null, source: 'residence' }
        : null,
    })),
  }) as unknown as Tree

const SETTINGS = {
  mode: 'blood',
  newer_on_top: true,
  family_sides: true,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: true,
  generation_labels: true,
}
let stored: typeof SETTINGS & Record<string, unknown>

function requests(path: string, method = 'GET'): { body: unknown }[] {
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
const patches = () => requests('/api/me/tree-settings', 'PATCH').map(({ body }) => body)

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  const method = ((input instanceof Request ? input.method : init?.method) ?? 'GET').toUpperCase()
  if (url.pathname === '/api/me/tree-settings') {
    if (method === 'PATCH') stored = { ...stored, ...JSON.parse(String(init?.body)) }
    return Response.json(stored)
  }
  if (url.pathname === '/api/tree') return Response.json({ ...tree(), up: null, down: null })
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const cardOf = (given: string, root: ParentNode = document.body) =>
  [...root.querySelectorAll<HTMLElement>('button.fam-node')].find((node) =>
    node.getAttribute('aria-label')?.startsWith(given),
  )!
const line = (given: string, part: string, root?: ParentNode) =>
  cardOf(given, root).querySelector(`.fam-node__${part}`)?.textContent?.trim() ?? null
const chips = () => [...document.body.querySelectorAll('.fam-node__you')]
const chipOwner = () =>
  chips().map((chip) => chip.closest('button.fam-node')!.getAttribute('aria-label')!.split(',')[0])

describe('the tree page’s cards', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    stored = { ...SETTINGS }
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
    await router.push(`/tree?focus=${mykola.focus_id}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  async function openView() {
    const trigger = [...document.body.querySelectorAll('button')].find(
      (button) => button.textContent?.trim() === 'View',
    )!
    trigger.click()
    await flushPromises()
  }
  const toggle = (label: string) =>
    [...document.body.querySelectorAll('.inator-toggle-field')]
      .find((field) => field.querySelector('.inator-toggle-field__label')?.textContent === label)!
      .querySelector<HTMLElement>('[role="switch"]')!
  const radio = (label: string) =>
    [...document.body.querySelectorAll<HTMLElement>('[role="radio"]')].find(
      (item) => item.textContent?.trim() === label,
    )!

  it('shows the patronymic on its own line by default, only for people who have one', async () => {
    await open()
    expect(line('Mykola', 'given')).toBe('Mykola')
    expect(line('Mykola', 'patronymic')).toBe('Petrovych')
    expect(line('Mykola', 'surname')).toBe('Kovalenko')
    expect(line('Stepan', 'patronymic')).toBeNull()
    // Age and city are off by default.
    expect(line('Mykola', 'years')).toBe('1921–1998')
    expect(line('Mykola', 'city')).toBeNull()
  })

  it('saves the Cards controls and keeps the lines it does not touch', async () => {
    stored = { ...stored, card_fields: ['patronymic', 'relation'] }
    await open()
    await openView()
    expect(toggle('Patronymic').getAttribute('aria-checked')).toBe('true')
    expect(toggle('Age').getAttribute('aria-checked')).toBe('false')

    toggle('Age').click()
    await flushPromises()
    toggle('City').click()
    await flushPromises()
    toggle('Patronymic').click()
    await flushPromises()
    radio('Large').click()
    await flushPromises()
    radio('Photo on top').click()
    await flushPromises()

    expect(patches()).toEqual([
      { card_fields: ['patronymic', 'relation', 'age'] },
      { card_fields: ['patronymic', 'relation', 'age', 'city'] },
      { card_fields: ['relation', 'age', 'city'] },
      { avatar_size: 'large' },
      { card_style: 'top' },
    ])
    expect(line('Mykola', 'patronymic')).toBeNull()
    expect(line('Mykola', 'years')).toBe('1921–1998 (76)')
    expect(line('Mykola', 'city')).toBe('Poltava')
    expect(cardOf('Mykola').classList).toContain('fam-node--top')
    expect(cardOf('Mykola').querySelector<HTMLElement>('.fam-portrait')!.style.width).toBe('56px')
  })

  it('opens with the saved cards: lines, photo size and style', async () => {
    stored = {
      ...stored,
      card_fields: ['age', 'city'],
      avatar_size: 'medium',
      card_style: 'top',
    }
    await open()
    expect(line('Mykola', 'patronymic')).toBeNull()
    expect(line('Mykola', 'city')).toBe('Poltava')
    // Only the people with a city get the line.
    expect(line('Stepan', 'city')).toBeNull()
    expect(cardOf('Mykola').classList).toContain('fam-node--top')
    expect(cardOf('Mykola').querySelector<HTMLElement>('.fam-portrait')!.style.width).toBe('40px')
    await openView()
    expect(toggle('Patronymic').getAttribute('aria-checked')).toBe('false')
    expect(toggle('City').getAttribute('aria-checked')).toBe('true')
    expect(radio('Medium').getAttribute('aria-checked')).toBe('true')
    expect(radio('Photo on top').getAttribute('aria-checked')).toBe('true')
  })

  it('gives each card its age: exact, reckoned from a bare year, approximate, or none', async () => {
    stored = { ...stored, card_fields: ['age'] }
    await open()
    // Dead, exact dates (the API's age at death).
    expect(line('Mykola', 'years')).toBe('1921–1998 (76)')
    // Dead, bare years, which the API gives no age for.
    expect(line('Kateryna', 'years')).toBe('1895–1971 (76)')
    // An approximate birth.
    expect(line('Petro Hryhorovych', 'years')).toBe('c.1890–1933 (~43)')
    // Unknown: no dates at all.
    expect(line('Mariia', 'years')).toBe('no dates')
    expect(cardOf('Kateryna').getAttribute('aria-label')).toContain('age 76')
  })
})

describe('the You chip', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ''
  })
  const look = { fields: ['patronymic'] as const, avatar: 'small' as const, style: 'side' as const }

  it.each(['side', 'top'] as const)(
    'marks the Home person only, also when someone else is the focus (%s)',
    (style) => {
      // The focus is Mykola; the member's Home person is his grandson Andrii.
      wrapper = mount(TreeCanvas, {
        props: { tree: tree(), cards: { ...look, style } },
        attachTo: document.body,
      })
      expect(chipOwner()).toEqual(['Andrii Petrovych Kovalenko'])
      expect(chips()[0]!.textContent).toBe('You')
      expect(cardOf('Andrii').getAttribute('aria-label')).toContain(', you')
      // The focus keeps its own highlight; the Home person's card has the chip, not that.
      expect(cardOf('Mykola').classList).toContain('fam-node--focus')
      expect(cardOf('Andrii').classList).not.toContain('fam-node--focus')
    },
  )

  it('is on the focus’s card when the focus is the Home person, and nowhere without one', async () => {
    wrapper = mount(TreeCanvas, {
      props: { tree: tree(idOf('Mykola')), cards: look },
      attachTo: document.body,
    })
    expect(chipOwner()).toEqual(['Mykola Petrovych Kovalenko'])
    await wrapper.setProps({ tree: tree(null) })
    expect(chips()).toHaveLength(0)
  })
})

describe('the mini family diagram', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ''
  })

  it.each([false, true])('keeps its plain card, without the chip (phone: %s)', (compact) => {
    wrapper = mount(MiniDiagram, {
      props: {
        tree: tree(),
        compact,
        cards: { fields: ['patronymic', 'age', 'city'], avatar: 'large', style: 'top' },
      },
      attachTo: document.body,
    })
    const card = cardOf('Mykola')
    const size = compact ? MINI_LAYOUT : MINI_DESKTOP_LAYOUT
    expect([card.style.width, card.style.height]).toEqual([`${size.nodeW}px`, `${size.nodeH}px`])
    expect(card.classList).not.toContain('fam-node--top')
    expect(line('Mykola', 'patronymic')).toBeNull()
    expect(line('Mykola', 'city')).toBeNull()
    expect(line('Mykola', 'years')).toBe('1921–1998')
    expect(card.querySelector<HTMLElement>('.fam-portrait')!.style.width).toBe(
      compact ? '16px' : '28px',
    )
    expect(chips()).toHaveLength(0)
  })
})

// The page lays the years out; happy-dom has no layout. The years box is 60 px and a character
// 6 px wide, and a line breaks where the page would: after a zero-width space or at a space.
describe('a lifespan too long for its card', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  const BOX = 60
  beforeEach(() => {
    const years = (el: HTMLElement) => el.classList.contains('fam-node__years')
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      if (years(this)) return BOX
      return this.classList.contains('fam-tree') ? 1280 : 0
    })
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.classList.contains('fam-tree') ? 800 : 0
    })
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      if (!years(this)) return 0
      const text = this.textContent ?? ''
      const wrapped =
        this.classList.contains('fam-node__years--wrap') &&
        !this.closest('.fam-tree--measure-years')
      const parts = wrapped ? text.split(/[​ ]/) : [text]
      return Math.max(...parts.map((part) => part.length * 6))
    })
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ''
    vi.restoreAllMocks()
  })
  const look = { fields: ['patronymic'] as const, avatar: 'small' as const, style: 'side' as const }
  /** Everyone "1900–1950" (54 px), but for the lifespans given. */
  const withLifespan = (lifespans: Record<string, string>) =>
    ({
      ...tree(),
      people: tree().people.map((person) => ({
        ...person,
        lifespan: lifespans[person.given!] ?? '1900–1950',
      })),
    }) as Tree
  const height = (given: string) => Number.parseFloat(cardOf(given).style.height)

  it('gives every card a second row for the years, broken after the dash, instead of cutting one', async () => {
    wrapper = mount(TreeCanvas, {
      props: { tree: withLifespan({}), cards: look },
      attachTo: document.body,
    })
    await flushPromises()
    const oneRow = height('Mykola')
    wrapper.unmount()

    wrapper = mount(TreeCanvas, {
      props: { tree: withLifespan({ Mykola: 'abt. 1921–bef. 1998' }), cards: look },
      attachTo: document.body,
    })
    await flushPromises()
    // "c.1921–<1998" is 72 px: two rows, "c.1921–" and "<1998", on every card alike.
    const span = cardOf('Mykola').querySelector<HTMLElement>('.fam-node__years')!
    expect(span.textContent).toBe('c.1921–​<1998')
    expect(span.classList).toContain('fam-node__years--wrap')
    expect(height('Mykola')).toBe(oneRow + 12)
    expect(height('Kateryna')).toBe(oneRow + 12)
    expect(span.title).toBe('')
  })

  it('keeps one row while every lifespan fits on it, shortened', async () => {
    // "calc. 1921–1998" is 90 px as the server writes it, "c.1921–1998" 66… and "b. c.1966" 54.
    wrapper = mount(TreeCanvas, {
      props: { tree: withLifespan({ Mykola: 'b. calc. 1966' }), cards: look },
      attachTo: document.body,
    })
    await flushPromises()
    expect(line('Mykola', 'years')).toBe('b. c.1966')
    expect(document.body.querySelector('.fam-node__years--wrap')).toBeNull()
  })

  it('goes back to one row once no lifespan needs two', async () => {
    wrapper = mount(TreeCanvas, {
      props: { tree: withLifespan({ Mykola: 'abt. 1921–bef. 1998' }), cards: look },
      attachTo: document.body,
    })
    await flushPromises()
    const twoRows = height('Mykola')
    await wrapper.setProps({ tree: withLifespan({}) })
    await flushPromises()
    expect(document.body.querySelector('.fam-node__years--wrap')).toBeNull()
    expect(height('Mykola')).toBe(twoRows - 12)
  })

  it('opens on the view fitted to the taller cards, as Fit would draw them', async () => {
    wrapper = mount(TreeCanvas, {
      props: { tree: withLifespan({ Mykola: 'abt. 1921–bef. 1998' }), cards: look },
      attachTo: document.body,
    })
    await flushPromises()
    expect(document.body.querySelector('.fam-node__years--wrap')).not.toBeNull()
    const layer = () =>
      document.body.querySelector<HTMLElement>('.fam-tree__layer')!.style.transform
    const opened = layer()
    ;(wrapper.vm as unknown as { fit: (animate?: boolean) => void }).fit(false)
    await flushPromises()
    expect(opened).toBe(layer())
  })

  it('puts the lifespan in a tooltip only when even two rows cut it', async () => {
    wrapper = mount(TreeCanvas, {
      props: { tree: withLifespan({ Mykola: 'bet. 1886/1888–1952/1954 (Julian)' }), cards: look },
      attachTo: document.body,
    })
    await flushPromises()
    const span = cardOf('Mykola').querySelector<HTMLElement>('.fam-node__years')!
    expect(span.title).toBe('bet. 1886/1888–1952/1954 (Julian)')
    expect(cardOf('Kateryna').querySelector<HTMLElement>('.fam-node__years')!.title).toBe('')
  })
})
