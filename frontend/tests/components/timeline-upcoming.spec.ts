import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { compileStyle, parse } from 'vue/compiler-sfc'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { ComboBox, FilterToolbar, SegmentedPicker, SelectChip } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import TimelinePlaceFilter from '../../src/components/timeline/TimelinePlaceFilter.vue'
import TimelineView from '../../src/views/timeline/TimelineView.vue'
import { summary } from '../support/proofFixtures'
import { path, requests } from '../support/sources'
import { lifespan, lifespanPage, timelineEvent } from '../support/timelineFixtures'
import type { UpcomingPage } from '../../src/api/contracts'
import { upcomingPage } from '../support/upcomingFixtures'

// Dashboard «See all» opens the Timeline's third order, Upcoming.
const mykola = lifespan('Mykola', 0, { year: 1921 }, { year: 1998 })
const everyone = lifespanPage(mykola.person, [mykola])
const page = (items: unknown[] = []) => ({
  items,
  total: items.length,
  has_more: false,
  next_cursor: null,
})

const sofiia = summary({ given: 'Sofiia', surname: 'Hrytsenko', living: true })
const stepan = summary({ given: 'Stepan', surname: 'Hrytsenko', living: false })
const hnat = summary({ given: 'Hnat', surname: 'Hrytsenko', living: false })
const mykolaP = summary({ given: 'Mykola', surname: 'Hrytsenko', living: true })
const liudmyla = summary({ given: 'Liudmyla', surname: 'Hrytsenko', living: true })
let n = 0
function date(kind: string, people: unknown[], years: number, inDays: number, on: string) {
  n += 1
  return {
    kind,
    event_id: `e-${n}`,
    date: '1 Jan 1900',
    on,
    in_days: inDays,
    place: null,
    place_text: null,
    years,
    people,
    ended: false,
    approx: null as string | null,
    month_only: false,
  }
}
const DATES = [
  date('birthday', [sofiia], 39, 0, '2026-12-30'),
  date('anniversary', [mykolaP, liudmyla], 46, 0, '2026-12-30'),
  date('birth', [stepan], 100, 1, '2026-12-31'),
  date('death', [hnat], 65, 3, '2027-01-02'),
]

const sent = (route: string) =>
  requests(mocks.fetcher.mock.calls)
    .filter((request) => path(request.url) === route)
    .map((request) => new URL(request.url).searchParams)

let dates: unknown[] = DATES
let offTypes: UpcomingPage['off_types'] = []

describe('the Timeline’s Upcoming order', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
      const route = path(url.href)
      if (route === '/upcoming')
        return Response.json(upcomingPage('2026-12-30', dates, url.searchParams, offTypes))
      if (route === '/timeline/people') return Response.json(everyone)
      if (route === '/timeline') return Response.json(page([timelineEvent(1921)]))
      return Response.json(page([]))
    })
    dates = DATES
    offTypes = []
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/timeline', component: TimelineView },
        { path: '/people/:id', component: { template: '<p>person page</p>' } },
      ],
    })
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.unstubAllGlobals()
  })

  async function visit(address: string) {
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }
  const orderSwitch = () =>
    wrapper!
      .findAllComponents(SegmentedPicker)
      .find((picker) => picker.attributes('aria-label') === 'Order of the events')!
  const rangeChip = () =>
    wrapper!
      .findAllComponents(SelectChip)
      .find((chip) => chip.props('ariaLabel') === 'How far ahead')!
  const groups = () =>
    [...document.body.querySelectorAll('.ik-date-group')].map((band) => ({
      day: band.textContent?.trim(),
      rows: [...(band.nextElementSibling?.querySelectorAll('.fam-row-title') ?? [])].map((row) =>
        row.textContent!.trim(),
      ),
    }))
  const rows = () => groups().flatMap((group) => group.rows)
  async function openFilters() {
    wrapper!.findComponent(FilterToolbar).vm.$emit('update:showFilters', true)
    await flushPromises()
  }

  it('lists the dates ahead grouped by day, from the address, without decades', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(sent('/upcoming').map((query) => query.get('days'))).toEqual(['14'])
    expect(sent('/timeline')).toEqual([]) // the events list is not asked for
    expect(orderSwitch().props('modelValue')).toBe('upcoming')
    expect(document.body.querySelector('.tl-decade')).toBeNull()
    const found = groups()
    expect(found.map((group) => group.rows)).toEqual([
      ['Sofiia Hrytsenko turns 39', 'Mykola and Liudmyla Hrytsenko: 46 years married'],
      ['Stepan Hrytsenko would be 100'],
      ['Hnat Hrytsenko died 65 years ago'],
    ])
    const text = document.body.textContent!
    expect(text).toContain('Today')
    expect(text).toContain('Tomorrow')
    // A day in the next year names its year.
    expect(text).toContain('Sat 2 Jan 2027')
    expect(text).toContain('in 3 days')
  })

  it('neither asks for nor draws the lifespans: the list comes first (audit 2 C-P2-3)', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(sent('/timeline/people')).toEqual([])
    expect(document.body.textContent).not.toContain('Lifespans')
    expect(rows()).toHaveLength(4)
    // Back on the events, the chart is asked for and shown again.
    orderSwitch().vm.$emit('update:modelValue', 'oldest')
    await flushPromises()
    expect(sent('/timeline/people')).toHaveLength(1)
    expect(document.body.textContent).toContain('Lifespans')
  })

  it('comes a page at a time, as the events: a year of a big archive (audit 2 C-P2-3)', async () => {
    const days = DATES.slice()
    DATES.splice(
      0,
      DATES.length,
      ...Array.from({ length: 120 }, (_, i) =>
        date('birthday', [sofiia], 39, Math.floor(i / 3), '2026-12-30'),
      ),
    )
    try {
      await visit('/timeline?scope=everyone&upcoming=366')
      expect(sent('/upcoming').map((query) => query.get('limit'))).toEqual(['50'])
      expect(rows()).toHaveLength(50)
      expect(document.body.textContent).toContain('120 dates')
      const more = () =>
        [...document.body.querySelectorAll('button')].find(
          (button) => button.textContent?.trim() === 'Load more',
        )!
      more().click()
      await flushPromises()
      expect(rows()).toHaveLength(100)
      more().click()
      await flushPromises()
      expect(rows()).toHaveLength(120)
      expect(more()).toBeUndefined()
    } finally {
      DATES.splice(0, DATES.length, ...days)
    }
  })

  describe("across the viewer's midnight", () => {
    const more = () =>
      [...document.body.querySelectorAll('button')].find(
        (button) => button.textContent?.trim() === 'Load more',
      )!
    const hundredTwenty = (today: string) =>
      Array.from({ length: 120 }, (_, i) =>
        date('birthday', [sofiia], 39, Math.floor(i / 3), today),
      )

    /** The server's clock: a cursor carries its day, as the real one does (`test_upcoming_pages`). */
    function serveWithClock(clock: { today: string }, refuseEvery = false) {
      mocks.fetcher.mockImplementation(async (input: unknown) => {
        const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
        const route = path(url.href)
        if (route === '/upcoming') {
          const cursor = url.searchParams.get('cursor')
          if (cursor && (refuseEvery || !cursor.startsWith(`${clock.today}:`))) {
            return Response.json(
              { detail: { code: 'cursor_query_mismatch', message: 'Cursor mismatch', params: {} } },
              { status: 400 },
            )
          }
          const query = new URLSearchParams(url.searchParams)
          if (cursor) query.set('cursor', cursor.split(':')[1]!)
          const reply = upcomingPage(clock.today, hundredTwenty(clock.today), query)
          return Response.json({
            ...reply,
            next_cursor: reply.next_cursor && `${clock.today}:${reply.next_cursor}`,
          })
        }
        if (route === '/timeline/people') return Response.json(everyone)
        if (route === '/timeline') return Response.json(page([timelineEvent(1921)]))
        return Response.json(page([]))
      })
    }

    it('restarts the list from the first page of the new day by itself', async () => {
      const clock = { today: '2026-12-30' }
      serveWithClock(clock)
      await visit('/timeline?scope=everyone&upcoming=366')
      more().click()
      await flushPromises()
      expect(rows()).toHaveLength(100)

      clock.today = '2026-12-31'
      more().click()
      await flushPromises()

      expect(document.body.textContent).not.toContain('Try again')
      expect(document.body.textContent).not.toContain('could not be loaded')
      expect(rows()).toHaveLength(50)
      const asked = sent('/upcoming').map((query) => query.get('cursor'))
      expect(asked).toEqual([null, '2026-12-30:50', '2026-12-30:100', null])

      more().click()
      await flushPromises()
      expect(rows()).toHaveLength(100)
      expect(sent('/upcoming').at(-1)!.get('cursor')).toBe('2026-12-31:50')
    })

    it('restarts again at a second midnight, in a tab left open', async () => {
      const clock = { today: '2026-12-30' }
      serveWithClock(clock)
      await visit('/timeline?scope=everyone&upcoming=366')

      clock.today = '2026-12-31'
      more().click()
      await flushPromises()
      clock.today = '2027-01-01'
      more().click()
      await flushPromises()

      expect(sent('/upcoming').map((query) => query.get('cursor'))).toEqual([
        null,
        '2026-12-30:50',
        null,
        '2026-12-31:50',
        null,
      ])
      expect(rows()).toHaveLength(50)
      expect(document.body.textContent).not.toContain('Try again')
    })

    it('keeps the rows and offers Try again when a page fails for another reason', async () => {
      serveWithClock({ today: '2026-12-30' })
      const served = mocks.fetcher.getMockImplementation()!
      mocks.fetcher.mockImplementation(async (input: unknown) => {
        const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
        if (path(url.href) === '/upcoming' && url.searchParams.get('cursor')) {
          return Response.json(
            { detail: { code: 'internal', message: 'Broken', params: {} } },
            { status: 500 },
          )
        }
        return served(input)
      })
      await visit('/timeline?scope=everyone&upcoming=366')

      more().click()
      await flushPromises()

      expect(document.body.textContent).toContain('Try again')
      expect(rows()).toHaveLength(50)
      expect(sent('/upcoming').map((query) => query.get('cursor'))).toEqual([null, '2026-12-30:50'])
    })

    it('says so instead of restarting for ever when the same day refuses again', async () => {
      serveWithClock({ today: '2026-12-30' }, true)
      await visit('/timeline?scope=everyone&upcoming=366')

      more().click()
      await flushPromises()
      expect(sent('/upcoming').map((query) => query.get('cursor'))).toEqual([
        null,
        '2026-12-30:50',
        null,
      ])

      more().click()
      await flushPromises()
      expect(sent('/upcoming')).toHaveLength(4)
      expect(document.body.textContent).toContain('Try again')
    })
  })

  it('ends with the months whose day is unknown (Approximate and month-only dates on)', async () => {
    const days = DATES.slice()
    DATES.push(
      { ...date('birthday', [sofiia], 50, 0, '2026-12-01'), month_only: true },
      { ...date('birth', [stepan], 90, 2, '2027-01-01'), month_only: true, approx: 'abt.' },
    )
    try {
      await visit('/timeline?scope=everyone&upcoming=14')
      expect(groups().slice(-2)).toEqual([
        { day: 'This month, day unknown', rows: ['Sofiia Hrytsenko turns 50'] },
        { day: 'January 2027, day unknown', rows: ['Stepan Hrytsenko would be abt. 90'] },
      ])
    } finally {
      DATES.splice(0, DATES.length, ...days)
    }
  })

  // The Upcoming range picker sits on the right.
  const rangeButton = () =>
    [...document.body.querySelectorAll<HTMLElement>('.ik-select-chip')].find((chip) =>
      chip.textContent?.includes('Next 14 days'),
    )!
  const orderControl = () =>
    document.body.querySelector<HTMLElement>('[aria-label="Order of the events"]')!
  const comesBefore = (one: Element, two: Element) =>
    Boolean(one.compareDocumentPosition(two) & Node.DOCUMENT_POSITION_FOLLOWING)

  it('keeps the range in the header, left of the order switch, on a computer', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    const header = rangeButton().closest('.ik-card__header')!
    expect(header.textContent).toContain('Upcoming')
    expect(orderControl().closest('.ik-card__header')).toBe(header)
    expect(comesBefore(rangeButton(), orderControl())).toBe(true)
  })

  const onAPhone = () =>
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: /max-width/.test(query),
      media: query,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }))

  it('offers no range on Newest first, where it means nothing', async () => {
    await visit('/timeline?scope=everyone')
    expect(rangeChip()).toBeUndefined()
  })

  it('offers no range on a phone on Newest first, or with every kind off', async () => {
    onAPhone()
    await visit('/timeline?scope=everyone')
    expect(rangeChip()).toBeUndefined()
    wrapper!.unmount()

    dates = []
    offTypes = ['birth', 'marriage', 'death']
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(rangeChip()).toBeUndefined()
  })

  it('takes the range to the order switch’s row on a phone, after the switch', async () => {
    onAPhone()
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(rangeButton().closest('.ik-card__header')).toBeNull()
    expect(orderControl().closest('.ik-card__header')).toBeNull()
    expect(comesBefore(orderControl(), rangeButton())).toBe(true)
    // In the switch's own row: what holds the two holds nothing of the list.
    let row: Element = rangeButton()
    while (!row.contains(orderControl())) row = row.parentElement!
    expect(row.querySelector('.fam-row-title')).toBeNull()
  })

  // On #221's board the switch's bar fell short of the row's end. The page has
  // no layout here, so the view's own styles and the kit's are put in and read the way a
  // browser lays out the switch's row: in a flex row it reaches the row's end only by growing
  // into the room left (nothing beside it growing too), in block flow only at full width.
  function withTheStyles() {
    const scope = [...document.body.querySelector('.tl-order')!.attributes].find((attribute) =>
      attribute.name.startsWith('data-v-'),
    )!.name
    const filename = resolve(import.meta.dirname, '../../src/views/timeline/TimelineView.vue')
    const view = parse(readFileSync(filename, 'utf8')).descriptor.styles.map(
      (style) =>
        compileStyle({ source: style.content, filename, id: scope, scoped: style.scoped }).code,
    )
    const kit = readFileSync(
      resolve(import.meta.dirname, '../../node_modules/@inator3000/ui-kit/dist/core.css'),
      'utf8',
    )
    const sheet = document.createElement('style')
    sheet.textContent = [kit, ...view].join('\n')
    document.head.append(sheet)
    return sheet
  }
  const reachesItsRowsEnd = (item: Element) => {
    const row = getComputedStyle(item.parentElement!)
    const own = getComputedStyle(item)
    const grows = (element: Element) =>
      Number.parseFloat(getComputedStyle(element).flexGrow || '0') > 0
    if (row.display === 'flex' || row.display === 'inline-flex')
      return (
        grows(item) &&
        [...item.parentElement!.children].every((other) => other === item || !grows(other))
      )
    return own.display !== 'inline' && ['', 'auto', '100%'].includes(own.width)
  }

  it('lets the order switch fill its row on a phone, in every order', async () => {
    onAPhone()
    for (const address of ['/timeline?scope=everyone', '/timeline?scope=everyone&upcoming=14']) {
      await visit(address)
      const sheet = withTheStyles()
      try {
        // The kit's sheet is in force (it lays the switch's segments out as a grid), so a kit
        // rule that stopped the switch growing would fail the next line, not pass unseen.
        expect(getComputedStyle(orderControl()).display, address).toBe('grid')
        expect(reachesItsRowsEnd(orderControl()), address).toBe(true)
        if (address.includes('upcoming')) {
          expect(orderControl().parentElement!.contains(rangeButton())).toBe(true)
          // The picker shares the row where both fit (#221): the switch starts from its
          // labels' width and grows from there; started from the row's, it would push the
          // picker under it on every phone.
          const own = getComputedStyle(orderControl())
          const basis = own.flexBasis && own.flexBasis !== 'auto' ? own.flexBasis : own.width
          expect(['', 'auto', 'max-content', 'fit-content', 'content']).toContain(basis)
        }
      } finally {
        sheet.remove()
        wrapper!.unmount()
        wrapper = null
      }
    }
  })

  it('takes a range from a week to a year, kept in the address', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(
      rangeChip()
        .props('options')
        .map((o: { label: string }) => o.label),
    ).toEqual(['Next 7 days', 'Next 14 days', 'Next 30 days', 'Next 3 months', 'Next year'])
    // «Next year» is 366 days: with a 29 February inside, 365 would end a day short and
    // drop the day before today.
    const year = rangeChip()
      .props('options')
      .find((o: { label: string }) => o.label === 'Next year') as { value: string }
    rangeChip().vm.$emit('update:modelValue', year.value)
    await flushPromises()
    expect(router.currentRoute.value.query.upcoming).toBe('366')
    expect(sent('/upcoming').at(-1)!.get('days')).toBe('366')
  })

  it('narrows to births, weddings or deaths by the event-type filter', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    await openFilters()
    const typeSelect = wrapper!.findComponent(ComboBox)
    expect(typeSelect.props('placeholder')).toBe('Births, marriages and deaths')
    expect(typeSelect.props('options').map((o: { value: string }) => o.value)).toEqual([
      'birth',
      'death',
      'marriage',
    ])
    typeSelect.vm.$emit('update:modelValue', ['birth'])
    await flushPromises()
    expect(router.currentRoute.value.query.type).toEqual(['birth'])
    expect(rows()).toEqual(['Sofiia Hrytsenko turns 39', 'Stepan Hrytsenko would be 100'])
    // The server narrows the list, so a page and the count are of the types chosen.
    expect(sent('/upcoming').at(-1)!.getAll('types')).toEqual(['birth'])
    expect(document.body.textContent).toContain('2 dates')
  })

  // Birthdays, wedding anniversaries and deaths can each be switched off.
  it('does not offer a kind that is off in Settings', async () => {
    dates = DATES.filter((item) => item.kind !== 'anniversary')
    offTypes = ['marriage']
    await visit('/timeline?scope=everyone&upcoming=14&type=marriage')
    await openFilters()
    const typeSelect = wrapper!.findComponent(ComboBox)
    expect(typeSelect.props('options').map((o: { value: string }) => o.value)).toEqual([
      'birth',
      'death',
    ])
    expect(typeSelect.props('placeholder')).toBe('Births and deaths')
    // A type that is off in an old address narrows nothing: the list shows what is on.
    expect(sent('/upcoming').at(-1)!.getAll('types')).toEqual([])
    expect(rows()).toHaveLength(3)
  })

  it('says it is loading, not that nothing comes round, on the way past a type that is off', async () => {
    dates = DATES.filter((item) => item.kind !== 'anniversary')
    offTypes = ['marriage']
    let answer = () => {}
    const server = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation((input: unknown) => {
      const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
      return path(url.href) === '/upcoming' && !url.searchParams.has('types')
        ? new Promise((resolve) => {
            answer = () => resolve(server(input))
          })
        : server(input)
    })
    await visit('/timeline?scope=everyone&upcoming=14&type=marriage')
    expect(document.body.textContent).toContain('Loading dates')
    expect(document.body.textContent).not.toContain('Nothing comes round')
    answer()
    await flushPromises()
    expect(rows()).toHaveLength(3)
  })

  it('settles when the request past a type that is off fails', async () => {
    dates = DATES.filter((item) => item.kind !== 'anniversary')
    offTypes = ['marriage']
    const server = mocks.fetcher.getMockImplementation()!
    // Each answer takes a moment, as on a network, so a page asking round and round is counted.
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      await new Promise((resolve) => setTimeout(resolve, 2))
      const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
      return path(url.href) === '/upcoming' && !url.searchParams.has('types')
        ? Response.json({ detail: 'Not now' }, { status: 503 })
        : server(input)
    })
    await visit('/timeline?scope=everyone&upcoming=14&type=marriage')
    await new Promise((resolve) => setTimeout(resolve, 50))
    await flushPromises()
    expect(sent('/upcoming')).toHaveLength(2)
    expect(document.body.textContent).toContain('Try again')
    await openFilters()
    expect(wrapper!.findComponent(ComboBox).props('placeholder')).toBe('Births and deaths')
  })

  it('still says all kinds are off when a page fails after that', async () => {
    dates = []
    offTypes = ['birth', 'marriage', 'death']
    await visit('/timeline?scope=everyone&upcoming=14')
    const server = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation((input: unknown) => {
      const url = new URL(input instanceof Request ? input.url : String(input), 'https://t.test')
      return path(url.href) === '/upcoming'
        ? Promise.resolve(Response.json({ detail: 'Not now' }, { status: 503 }))
        : server(input)
    })
    orderSwitch().vm.$emit('update:modelValue', 'newest')
    await flushPromises()
    orderSwitch().vm.$emit('update:modelValue', 'upcoming')
    await flushPromises()
    expect(document.body.textContent).toContain('Try again')
    expect(rangeChip()).toBeUndefined()
    await openFilters()
    expect(wrapper!.findComponent(ComboBox).exists()).toBe(false)
    expect(document.body.textContent).toContain('All are off in Settings.')
  })

  it('keeps the rows while another range is on its way', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    const before = rows().length
    expect(before).toBeGreaterThan(0)
    let answer = () => {}
    const server = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(
      (input: unknown) =>
        new Promise((resolve) => {
          answer = () => resolve(server(input))
        }),
    )
    rangeChip().vm.$emit('update:modelValue', '30')
    await flushPromises()
    expect(rows()).toHaveLength(before)
    expect(document.body.textContent).not.toContain('Loading dates')
    answer()
    await flushPromises()
  })

  it('names the one kind left in the filter', async () => {
    dates = DATES.filter((item) => item.kind === 'death')
    offTypes = ['birth', 'marriage']
    await visit('/timeline?scope=everyone&upcoming=14')
    await openFilters()
    expect(wrapper!.findComponent(ComboBox).props('placeholder')).toBe('Deaths')
  })

  it('says all kinds are off and points to Settings, with no range to pick', async () => {
    dates = []
    offTypes = ['birth', 'marriage', 'death']
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(document.body.textContent).toContain('Upcoming dates are off')
    expect(document.body.textContent).toContain('Settings → Archive → Upcoming dates')
    expect(document.body.querySelector('a[href="/settings/archive"]')).not.toBeNull()
    expect(rangeChip()).toBeUndefined()
    expect(document.body.textContent).not.toContain('0 dates')
    await openFilters()
    expect(wrapper!.findComponent(ComboBox).exists()).toBe(false)
    expect(document.body.textContent).toContain('All are off in Settings.')
  })

  it('says what the switches leave when nothing comes round', async () => {
    dates = []
    offTypes = ['birth']
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(document.body.textContent).toContain(
      'No wedding anniversaries or death anniversaries in the next 14 days.',
    )
  })

  it('turns off the filters it cannot use, and says why', async () => {
    await visit('/timeline?scope=everyone&upcoming=14&place=pl-1&type=burial')
    // Whose relatives means nothing here: its place holds whose dates (everyone's or the
    // close family's).
    const labels = wrapper!.findAllComponents(SelectChip).map((chip) => chip.props('ariaLabel'))
    expect(labels).not.toContain('Whose relatives')
    expect(labels).toContain('Whose dates')
    await openFilters()
    expect(wrapper!.findComponent(FilterToolbar).props('searchDisabled')).toBe(true)
    expect(wrapper!.findComponent(TimelinePlaceFilter).exists()).toBe(false)
    expect(document.body.textContent).toContain('Upcoming lists everyone')
    // A type that never comes round is no filter here.
    expect(wrapper!.findComponent(FilterToolbar).props('activeCount')).toBe(0)
    expect(rows()).toHaveLength(4)
  })

  it('asks for the close family’s dates only, kept in the address, where the scope chip stood', async () => {
    await visit('/timeline?scope=everyone&upcoming=14')
    expect(sent('/upcoming').at(-1)!.get('close')).toBeNull()

    wrapper!
      .findAllComponents(SelectChip)
      .find((chip) => chip.props('ariaLabel') === 'Whose dates')!
      .vm.$emit('update:modelValue', 'close')
    await flushPromises()

    expect(sent('/upcoming').at(-1)!.get('close')).toBe('true')
    expect(router.currentRoute.value.query.close).toBe('true')

    // Back to the events: the close family is an Upcoming filter only.
    orderSwitch().vm.$emit('update:modelValue', 'newest')
    await flushPromises()
    expect(router.currentRoute.value.query.close).toBeUndefined()
  })

  it('switches between the events and Upcoming on the order switch', async () => {
    await visit('/timeline')
    orderSwitch().vm.$emit('update:modelValue', 'upcoming')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ scope: 'everyone', upcoming: '14' })
    expect(rows()).toHaveLength(4)

    orderSwitch().vm.$emit('update:modelValue', 'oldest')
    await flushPromises()
    expect(router.currentRoute.value.query.upcoming).toBeUndefined()
    expect(sent('/timeline').at(-1)!.get('order')).toBe('oldest')
    expect(document.body.querySelector('.tl-decade')).not.toBeNull()
    // Upcoming is not remembered as the order: the menu's Timeline opens on the events.
    expect(localStorage.getItem('familyinator.timeline.order')).toBe('oldest')
  })

  it('comes back to the same list from a person', async () => {
    await visit('/timeline?scope=everyone&upcoming=30&type=death')
    document.body.querySelector<HTMLAnchorElement>('.ik-date-group + .ik-card__rows a')!.click()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(`/people/${hnat.id}`)
    router.back()
    await flushPromises()
    await new Promise((resolve) => setTimeout(resolve, 0))
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({
      scope: 'everyone',
      upcoming: '30',
      type: 'death',
    })
    expect(rows()).toEqual(['Hnat Hrytsenko died 65 years ago'])
  })
})
