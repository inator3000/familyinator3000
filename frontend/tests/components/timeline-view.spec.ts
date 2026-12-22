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

import { ComboBox, FilterToolbar, SegmentedPicker, SelectChip } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { Lifespan, TimelinePeople } from '../../src/api/contracts'
import LifespanChart from '../../src/components/timeline/LifespanChart.vue'
import TimelinePlaceFilter from '../../src/components/timeline/TimelinePlaceFilter.vue'
import TimelineView from '../../src/views/timeline/TimelineView.vue'
import { summary } from '../support/proofFixtures'
import { path, requests } from '../support/sources'
import { lifespan, lifespanPage, timelineEvent } from '../support/timelineFixtures'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'
import { signInAs } from '../support/signIn'

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

const mykola = lifespan(
  'Mykola',
  0,
  { year: 1921, conflict: true },
  { year: 1998 },
  {
    lifespan: '1921–1998',
  },
)
const petro = lifespan('Petro', 1, { year: 1890, approx: true }, { year: 1933, approx: true })
const hryhorii = lifespan('Hryhorii', 2, { year: 1860 }, null)
const andrii = lifespan('Andrii', -2, { year: 1994 }, null, { living: true })
const ancestors: TimelinePeople = lifespanPage(mykola.person, [hryhorii, petro, mykola])
const everyone: TimelinePeople = lifespanPage(mykola.person, [hryhorii, petro, mykola, andrii])

const page = (items: unknown[] = []) => ({
  items,
  total: items.length,
  has_more: false,
  next_cursor: null,
})

const sent = (route: string) =>
  requests(mocks.fetcher.mock.calls)
    .filter((request) => path(request.url) === route)
    .map((request) => new URL(request.url).searchParams)

type Answer = unknown | Promise<unknown>
let answers: Record<string, (query: URLSearchParams) => Answer>

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

describe('Timeline', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    mocks.fetcher.mockReset()
    answers = {
      '/timeline/people': () => ancestors,
      '/timeline': () => page([timelineEvent(1921)]),
      '/people': () => page([]),
      '/places': () => page([]),
    }
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
      const route = path(url.href)
      const answer = answers[route]?.(url.searchParams)
      if (answer === undefined) return Response.json({ detail: 'not mocked' }, { status: 500 })
      const body = await answer
      return body instanceof Response ? body : Response.json(body)
    })
    setActivePinia(createPinia())
    signInAs('owner')
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/timeline', component: TimelineView },
        { path: '/people/:id', component: { template: '<p>person page</p>' } },
        { path: '/places/:id', component: { template: '<p>place page</p>' } },
        { path: '/tree', component: { template: '<p>tree</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit(address: string) {
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  for (const [what, route] of [
    ['events', '/timeline'],
    ['lifespans', '/timeline/people'],
  ] as const) {
    it(`offers «Try again» when the ${what} could not be loaded, and loads them again`, async () => {
      failOnce(mocks.fetcher, route)
      await visit('/timeline')
      await tryAgain()
      expect(requestsTo(mocks.fetcher, route)).toBe(2)
    })
  }

  // The list stood under an empty Lifespans card and jumped down when the chart came, and the
  // header grew by a line with the person's name.
  it('brings the events in under the lifespans, and holds the header’s line for the name', async () => {
    const chart = deferred<unknown>()
    answers['/timeline/people'] = () => chart.promise
    await visit('/timeline')
    const titles = () =>
      [...document.body.querySelectorAll('main h2')].map((title) => title.textContent?.trim())
    const line = () => document.body.querySelector('.ik-page-header p')?.textContent
    expect(titles()).toContain('Lifespans')
    expect(titles()).not.toContain('Events')
    // A no-break space: the line is there, and says nothing yet.
    expect(line()).toBe('\u00a0')

    chart.resolve(ancestors)
    await flushPromises()
    expect(titles()).toContain('Events')
    expect(line()?.trim()).toBeTruthy()
  })

  // The Timeline's Events read better newest first: so by default, with a remembered
  // switch.
  describe('Events order', () => {
    const decades = () =>
      [...document.body.querySelectorAll<HTMLElement>('.tl-decade')].map(
        (group) => group.dataset.decade,
      )
    const orderSwitch = () =>
      wrapper!
        .findAllComponents(SegmentedPicker)
        .find((picker) => picker.attributes('aria-label') === 'Order of the events')!

    beforeEach(() => {
      // The server keeps the order it is asked for; undated events last either way.
      answers['/timeline'] = (query) =>
        page(
          query.get('order') === 'oldest'
            ? [timelineEvent(1921), timelineEvent(1950), timelineEvent(null)]
            : [timelineEvent(1950), timelineEvent(1921), timelineEvent(null)],
        )
    })

    it('lists the newest events first by default, undated ones last', async () => {
      await visit('/timeline')
      expect(sent('/timeline').at(-1)!.get('order')).toBe('newest')
      expect(decades()).toEqual(['1950', '1920', 'none'])
      expect(orderSwitch().props('modelValue')).toBe('newest')
    })

    it('switches to oldest first and keeps it after a reload', async () => {
      await visit('/timeline')
      orderSwitch().vm.$emit('update:modelValue', 'oldest')
      await flushPromises()
      expect(sent('/timeline').at(-1)!.get('order')).toBe('oldest')
      expect(decades()).toEqual(['1920', '1950', 'none'])
      // The direction is no filter: the address stays clean.
      expect(router.currentRoute.value.query).toEqual({})

      wrapper!.unmount()
      wrapper = null
      mocks.fetcher.mockClear()
      await visit('/timeline')
      expect(sent('/timeline').map((query) => query.get('order'))).toEqual(['oldest'])
      expect(decades()).toEqual(['1920', '1950', 'none'])
    })
  })

  it('asks for the person, scope, types and place the address names', async () => {
    await visit('/timeline?person=P1&scope=everyone&type=birth&type=death&place=PL1')

    const chart = sent('/timeline/people').at(-1)!
    expect(chart.get('person_id')).toBe('P1')
    expect(chart.get('scope')).toBe('everyone')
    // Types and place narrow the list only.
    expect(chart.has('types')).toBe(false)
    expect(chart.has('place_id')).toBe(false)

    const list = sent('/timeline').at(-1)!
    expect(list.get('person_id')).toBe('P1')
    expect(list.get('scope')).toBe('everyone')
    expect(list.getAll('types')).toEqual(['birth', 'death'])
    expect(list.get('place_id')).toBe('PL1')
  })

  it('defaults to the server focus and ancestors, with nothing in the address', async () => {
    await visit('/timeline')
    const chart = sent('/timeline/people').at(-1)!
    expect(chart.has('person_id')).toBe(false)
    expect(chart.get('scope')).toBe('ancestors')
    expect(document.body.textContent).toContain('Ancestors of Mykola Kovalenko')
  })

  it('writes the scope, the types, the place and the person back into the address', async () => {
    await visit('/timeline')

    wrapper!.findComponent(SelectChip).vm.$emit('update:modelValue', 'everyone')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ scope: 'everyone' })
    expect(sent('/timeline/people').at(-1)!.get('scope')).toBe('everyone')

    wrapper!.findComponent(FilterToolbar).vm.$emit('update:showFilters', true)
    await flushPromises()
    wrapper!.findComponent(ComboBox).vm.$emit('update:modelValue', ['marriage', 'birth'])
    await flushPromises()
    wrapper!.findComponent(TimelinePlaceFilter).vm.$emit('update:modelValue', 'PL7')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({
      scope: 'everyone',
      type: ['marriage', 'birth'],
      place: 'PL7',
    })
    expect(sent('/timeline').at(-1)!.getAll('types')).toEqual(['marriage', 'birth'])

    answers['/people'] = () => page([summary({ id: 'P-HANNA', display_name: 'Hanna Kovalenko' })])
    const search = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Search people for the timeline"]',
    )!
    search.value = 'Hanna'
    search.dispatchEvent(new Event('input'))
    await wait(260)
    await flushPromises()
    document.body
      .querySelector<HTMLElement>('[aria-label="Show the timeline of Hanna Kovalenko"]')!
      .click()
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({
      person: 'P-HANNA',
      scope: 'everyone',
      type: ['marriage', 'birth'],
      place: 'PL7',
    })
    expect(sent('/timeline/people').at(-1)!.get('person_id')).toBe('P-HANNA')

    // Back to the defaults: the reset clears types and place, ancestors leaves the address.
    wrapper!.findComponent(FilterToolbar).vm.$emit('reset')
    await flushPromises()
    wrapper!.findComponent(SelectChip).vm.$emit('update:modelValue', 'ancestors')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ person: 'P-HANNA' })
  })

  it('searches places through the native input and applies the picked place to the address', async () => {
    answers['/places'] = (query) =>
      page(query.get('q') === 'Kyiv' ? [{ id: 'PL-KYIV', full_name: 'Kyiv, Ukraine' }] : [])
    await visit('/timeline')
    wrapper!.findComponent(FilterToolbar).vm.$emit('update:showFilters', true)
    await flushPromises()
    const input = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Search places"]',
    )!
    input.focus()
    input.value = 'Kyiv'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    await wait(260)
    await flushPromises()
    expect(sent('/places').at(-1)!.get('q')).toBe('Kyiv')
    const option = [...document.body.querySelectorAll<HTMLElement>('[role="option"]')].find((el) =>
      el.textContent?.includes('Kyiv, Ukraine'),
    )!
    expect(option).toBeDefined()
    option.click()
    await flushPromises()
    expect(router.currentRoute.value.query.place).toBe('PL-KYIV')
    expect(sent('/timeline').at(-1)!.get('place_id')).toBe('PL-KYIV')
  })

  it("never shows the previous person's events when the next person's fail", async () => {
    await visit('/timeline')
    expect(document.body.querySelectorAll('.tl-event')).toHaveLength(1)

    answers['/timeline'] = () => Response.json({ detail: 'down' }, { status: 503 })
    await router.push('/timeline?person=P-PETRO')
    await flushPromises()
    expect(document.body.querySelectorAll('.tl-event')).toHaveLength(0)
  })

  it("never shows the previous scope's events when the next scope's fail", async () => {
    await visit('/timeline?person=P-PETRO')
    expect(document.body.querySelectorAll('.tl-event')).toHaveLength(1)

    answers['/timeline'] = () => Response.json({ detail: 'down' }, { status: 503 })
    await router.push('/timeline?person=P-PETRO&scope=descendants')
    await flushPromises()
    expect(document.body.querySelectorAll('.tl-event')).toHaveLength(0)
  })

  it('keeps the events on screen while a narrower filter loads', async () => {
    await visit('/timeline')
    const slow = deferred<Response>()
    answers['/timeline'] = () => slow.promise
    await router.push('/timeline?type=birth')
    await flushPromises()
    expect(document.body.querySelectorAll('.tl-event')).toHaveLength(1)
    slow.resolve(Response.json(page([])))
    await flushPromises()
  })

  it('keeps the newest filter when an older lifespans answer arrives late', async () => {
    const slow = deferred<TimelinePeople>()
    answers['/timeline/people'] = (query) =>
      query.get('scope') === 'everyone' ? everyone : slow.promise
    await visit('/timeline')

    wrapper!.findComponent(SelectChip).vm.$emit('update:modelValue', 'everyone')
    await flushPromises()
    expect(document.body.querySelector('[aria-label^="Andrii Kovalenko"]')).not.toBeNull()

    slow.resolve(lifespanPage(mykola.person, [mykola]))
    await flushPromises()
    expect(document.body.querySelector('[aria-label^="Andrii Kovalenko"]')).not.toBeNull()
    expect(document.body.querySelectorAll('.tl-row')).toHaveLength(4)
  })

  it('keeps the newest person search when an older one answers late', async () => {
    const slow = deferred<unknown>()
    answers['/people'] = (query) =>
      query.get('q') === 'Myk'
        ? slow.promise
        : page([summary({ id: 'P-HANNA', display_name: 'Hanna Kovalenko' })])
    await visit('/timeline')
    const search = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Search people for the timeline"]',
    )!
    search.value = 'Myk'
    search.dispatchEvent(new Event('input'))
    await wait(260)
    search.value = 'Hanna'
    search.dispatchEvent(new Event('input'))
    await wait(260)
    await flushPromises()

    slow.resolve(page([summary({ id: 'P-MYKOLA', display_name: 'Mykola Kovalenko' })]))
    await flushPromises()
    const rows = [...document.body.querySelectorAll('[aria-label^="Show the timeline of"]')]
    expect(rows.map((row) => row.getAttribute('aria-label'))).toEqual([
      'Show the timeline of Hanna Kovalenko',
    ])
  })

  it('does not reload when the page is left', async () => {
    await visit('/timeline?scope=everyone')
    const before = [sent('/timeline/people').length, sent('/timeline').length]
    await router.push('/people/P1')
    await flushPromises()
    expect([sent('/timeline/people').length, sent('/timeline').length]).toEqual(before)
  })

  it('opens the person from their bar', async () => {
    await visit('/timeline')
    const bar = document.body.querySelector<HTMLAnchorElement>(
      '[aria-label="Mykola Kovalenko, 1921–1998, conflicting dates"]',
    )!
    bar.click()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(`/people/${mykola.person.id}`)
  })

  it('lists events by decade with linked people and places, then and now', async () => {
    answers['/timeline'] = () =>
      page([
        timelineEvent(1921, {
          participants: [
            {
              display_name: 'Ivan Shevchuk',
              role: 'godparent',
              position: 0,
              person_id: 'P-IVAN',
              family_id: null,
              preferred: true,
            },
            {
              display_name: 'Mykola Kovalenko',
              role: 'principal',
              position: 1,
              person_id: 'P-MYKOLA',
              family_id: null,
              preferred: true,
            },
          ],
          place: {
            id: 'PL-VS',
            type: 'settlement',
            name: 'Velyki Sorochyntsi',
            name_today: 'Velyki Sorochyntsi',
            name_then: 'Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
            name_now: 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
          },
          proof: 'conflicting',
        }),
        timelineEvent(1933, { type: 'death', label: 'Death', place_text: 'Lubny' }),
        timelineEvent(null, { type: 'residence', label: 'Residence' }),
      ])
    await visit('/timeline')

    const decades = [...document.body.querySelectorAll('[data-decade] h3')].map((h) =>
      h.textContent?.trim(),
    )
    expect(decades).toEqual(['1920s', '1930s', 'No date'])

    const first = document.body.querySelector('[data-decade="1920"] .tl-event')!
    const people = [...first.querySelectorAll('.tl-event__person')].map((p) =>
      p.textContent?.replace(/\s+/g, ' ').trim(),
    )
    expect(people).toEqual(['Mykola Kovalenko', 'godparent Ivan Shevchuk'])
    expect(first.querySelector('a.tl-event__type')?.textContent?.trim()).toBe('Birth')
    expect(first.querySelector('a.tl-event__type')?.getAttribute('href')).toMatch(/^\/events\/.+/)
    expect(first.querySelector('a[href="/people/P-MYKOLA"]')).not.toBeNull()
    const placeLink = first.querySelector<HTMLAnchorElement>('a[href="/places/PL-VS"]')!
    expect(placeLink.textContent).toBe('Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia')
    expect(first.textContent).toContain('now: … Myrhorod raion, Poltava oblast')
    expect(
      first.querySelector('[aria-label="Conflicting records"], .fam-mark--conflicting'),
    ).not.toBeNull()

    // A place only as written: plain text, no link.
    const second = document.body.querySelector('[data-decade="1930"] .tl-event')!
    expect(second.textContent).toContain('Lubny')
    expect(second.querySelector('a[href^="/places/"]')).toBeNull()
  })

  it('draws Everyone of a big archive a page at a time, its axis and counts whole (audit 2 C-P2-3)', async () => {
    // 250 cousins of Mykola's generation; the oldest, Hryhorii, comes on the last page.
    const cousins = Array.from({ length: 249 }, (_, i) =>
      lifespan(`Cousin${i}`, 0, { year: 1900 + (i % 50) }, null),
    )
    const big = [...cousins, hryhorii]
    answers['/timeline/people'] = (query) => lifespanPage(mykola.person, big, query)
    await visit('/timeline?scope=everyone')
    expect(sent('/timeline/people').map((query) => query.get('limit'))).toEqual(['100'])
    const bars = () => document.body.querySelectorAll('.tl-chart .tl-row').length
    expect(bars()).toBe(100)
    // The generation says how many it has in all; the axis starts before Hryhorii's 1860.
    expect(document.body.querySelector('.tl-group__count')!.textContent).toBe('249')
    expect(document.body.querySelector('.tl-chart__tick')!.textContent).toBe('1860')
    const more = () =>
      [...document.body.querySelectorAll('.tl-chart button')].find(
        (button) => button.textContent?.trim() === 'Load more',
      ) as HTMLButtonElement | undefined
    more()!.click()
    await flushPromises()
    expect(bars()).toBe(200)
    more()!.click()
    await flushPromises()
    expect(bars()).toBe(250)
    expect(more()).toBeUndefined()
  })

  it('says when there are no people yet', async () => {
    answers['/timeline/people'] = () => lifespanPage(null, [])
    answers['/timeline'] = () => page([])
    await visit('/timeline')
    expect(document.body.textContent).toContain('No people yet')
    expect(document.body.querySelector('.tl-chart')).toBeNull()
    // A real link, so it opens in a new tab on Cmd/Ctrl/middle click too.
    const open = [...document.body.querySelectorAll('a')].find(
      (link) => link.textContent?.trim() === 'Open the tree',
    )
    expect(open?.getAttribute('href')).toBe('/tree')
  })

  it('says when nobody else is in scope, with an action back to the focus', async () => {
    answers['/timeline/people'] = () => lifespanPage(mykola.person, [mykola])
    await visit('/timeline')
    expect(document.body.textContent).toContain('No ancestors recorded')
    expect(document.body.querySelector('.tl-chart')).toBeNull()

    // A link to the profile: Cmd/Ctrl+click or a middle click opens it in a new tab.
    const open = [...document.body.querySelectorAll('a')].find((link) =>
      link.textContent?.includes('Open'),
    )!
    expect(open.getAttribute('href')).toBe(`/people/${mykola.person.id}`)
    open.click()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(`/people/${mykola.person.id}`)
  })

  it('says when no events match the filters', async () => {
    answers['/timeline'] = () => page([])
    await visit('/timeline?type=divorce')
    expect(document.body.textContent).toContain('No events match')
  })

  it('offers the home person when the address names someone not in the archive', async () => {
    const gone = () =>
      Response.json(
        { detail: { code: 'person.not_found', message: 'Person not found' } },
        { status: 404 },
      )
    answers['/timeline/people'] = gone
    answers['/timeline'] = gone
    await visit('/timeline?person=GONE')
    expect(document.body.textContent).toContain('This person is not in the archive')
  })
})

describe('Lifespan chart on a phone', () => {
  const sizes = { client: 340, scroll: 819 }
  const restore: (() => void)[] = []
  function stub(name: 'clientWidth' | 'scrollWidth', value: () => number) {
    const before = Object.getOwnPropertyDescriptor(HTMLElement.prototype, name)
    Object.defineProperty(HTMLElement.prototype, name, {
      configurable: true,
      get(this: HTMLElement) {
        return this.classList.contains('tl-chart__frame') ? value() : 0
      },
    })
    restore.push(() => {
      if (before) Object.defineProperty(HTMLElement.prototype, name, before)
      else delete (HTMLElement.prototype as unknown as Record<string, unknown>)[name]
    })
  }
  beforeEach(() => {
    stub('clientWidth', () => sizes.client)
    stub('scrollWidth', () => sizes.scroll)
  })
  afterEach(() => {
    for (const undo of restore.splice(0)) undo()
  })

  function mountChart(people: Lifespan[], focus = mykola.person) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:any(.*)', component: { template: '<p />' } }],
    })
    return mount(LifespanChart, {
      props: { people, focus, bounds: lifespanPage(focus, people), today: 2026 },
      global: { plugins: [router] },
      attachTo: document.body,
    })
  }
  const frame = (root: ReturnType<typeof mountChart>) =>
    root.find('.tl-chart__frame').element as HTMLElement

  it('scrolls the focus bar start to a quarter from the left edge', async () => {
    sizes.scroll = 819
    const root = mountChart([hryhorii, petro, mykola])
    await flushPromises()
    // Axis 1850–2032 over 819 px: 1921 sits at 319.5 px, less a quarter of 340.
    expect(frame(root).scrollLeft).toBeCloseTo(319.5 - 85, 0)

    // The next page comes in below: the frame stays where the reader scrolled it.
    frame(root).scrollLeft = 30
    const andrii = lifespan('Andrii', -2, { year: 1994 }, null, { living: true })
    await root.setProps({ people: [hryhorii, petro, mykola, andrii] })
    await flushPromises()
    expect(frame(root).scrollLeft).toBe(30)
    root.unmount()

    // Another scope is a chart of its own (the Timeline mounts one per list): the focus is
    // found again.
    const later = lifespan('Andrii', 0, { year: 1994 }, null, { living: true })
    const again = mountChart([mykola, later], later.person)
    await flushPromises()
    const axisFrom = 1910 // 1921 − 5, floored to the decade
    const start = ((1994 - axisFrom) / (2032 - axisFrom)) * 819
    expect(frame(again).scrollLeft).toBeCloseTo(Math.min(start - 85, 819 - 340), 0)
    again.unmount()
  })

  it('leaves the frame alone when everything fits', async () => {
    sizes.scroll = 340
    const root = mountChart([hryhorii, petro, mykola])
    await flushPromises()
    expect(frame(root).scrollLeft).toBe(0)
    root.unmount()
    sizes.scroll = 819
  })
})

describe('Lifespan chart', () => {
  const today = 2026
  const people: Lifespan[] = [
    lifespan('Hryhorii', 2, { year: 1860, approx: true }, { year: 1920, conflict: true }),
    lifespan('Mariia', 2, null, null, { lifespan: 'no dates' }),
    petro,
    mykola,
    lifespan('Liudmyla', null, { year: 1951 }, null, { living: true }),
    andrii,
  ]

  function chart() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:any(.*)', component: { template: '<p />' } }],
    })
    return mount(LifespanChart, {
      props: { people, focus: mykola.person, bounds: lifespanPage(null, people), today },
      global: { plugins: [router] },
    })
  }
  const row = (root: ReturnType<typeof chart>, given: string) =>
    root.find(`[aria-label^="${given} Kovalenko"]`)

  it('groups the bars by generation from the focus', () => {
    const root = chart()
    const labels = root.findAll('[data-generation] h3').map((h) => h.text().replace(/\s+\d+$/, ''))
    expect(labels).toEqual(['Grandparents', 'Parents', 'Mykola', 'Grandchildren', 'Not connected'])
  })

  it('marks approximate, conflicting, living and unknown ends', () => {
    const root = chart()
    const hryhorii = row(root, 'Hryhorii')
    expect(hryhorii.attributes('data-start')).toBe('approx')
    expect(hryhorii.attributes('data-end')).toBe('conflict')
    expect(hryhorii.find('.tl-bar').classes()).toContain('tl-bar--start-approx')
    expect(hryhorii.find('.tl-bar__hatch--end').exists()).toBe(true)
    expect(hryhorii.find('.tl-bar__hatch--start').exists()).toBe(false)

    const liudmyla = row(root, 'Liudmyla')
    expect(liudmyla.attributes('data-end')).toBe('open')
    expect(liudmyla.find('.tl-bar__tail').exists()).toBe(true)

    expect(row(root, 'Mykola').find('.tl-bar__hatch--start').exists()).toBe(true)
    expect(row(root, 'Petro').attributes('data-end')).toBe('approx')
    expect(row(root, 'Petro').find('.tl-bar__tail').exists()).toBe(false)

    const mariia = row(root, 'Mariia')
    expect(mariia.attributes('data-start')).toBe('none')
    expect(mariia.find('.tl-bar').exists()).toBe(false)
    expect(mariia.text()).toContain('no dates')
  })

  it('draws the axis from before the earliest start to today', () => {
    const root = chart()
    // At the phone's scale (4.5 px a year) 1850 would stick out and 2020, 2010 crowd "today".
    const ticks = root.findAll('[data-tick]').map((tick) => Number(tick.text()))
    expect(ticks[0]).toBe(1860)
    expect(ticks.at(-1)).toBe(2000)
    expect(root.findAll('.tl-chart__gridline')).toHaveLength(18)
    expect(root.find('.tl-chart__today-label').text()).toBe('today')
    // The living bar ends at the today line; its tail starts there.
    const liudmyla = row(root, 'Liudmyla')
    const end =
      Number.parseFloat(
        liudmyla
          .find('.tl-bar')
          .attributes('style')!
          .match(/left: ([\d.]+)%/)![1]!,
      ) +
      Number.parseFloat(
        liudmyla
          .find('.tl-bar')
          .attributes('style')!
          .match(/width: ([\d.]+)%/)![1]!,
      )
    const tail = Number.parseFloat(
      liudmyla
        .find('.tl-bar__tail')
        .attributes('style')!
        .match(/left: ([\d.]+)%/)![1]!,
    )
    expect(end).toBeCloseTo(tail, 3)
  })
})
