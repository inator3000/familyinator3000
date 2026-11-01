import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced (the portraits' requests).
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { NPopover } from 'naive-ui'
import type { Upcoming } from '../../src/api/contracts'
import UpcomingRows from '../../src/components/UpcomingRows.vue'
import { upcomingText } from '../../src/lib/upcoming'
import { summary } from '../support/proofFixtures'

// Misaka 20820: «married - maybe show full name/mini profile on hover, бо по імені важко
// зрозуміти».
const person = (
  id: string,
  given: string,
  patronymic: string,
  surname: string | null,
  lifespan: string,
) =>
  ({
    ...summary({ given, surname, living: true }),
    id,
    display_name: [given, patronymic, surname].filter(Boolean).join(' '),
    birth_surname: 'unknown',
    lifespan,
    portrait_url: null,
  }) as unknown as Upcoming['people'][number]

const mykola = person('m', 'Mykola', 'Petrovych', 'Hrytsenko', 'b. 1952')
const liudmyla = person('l', 'Liudmyla', 'Ivanivna', 'Hrytsenko', 'b. 1955')
const hanna = person('h', 'Hanna', 'Olehivna', 'Koval', 'b. 1984')
const noSurname = person('n', 'Oryna', '', null, 'abt. 1890 – 1933')

const date = (kind: Upcoming['kind'], people: Upcoming['people'], ended = false, id = 'e1') =>
  ({
    kind,
    event_id: id,
    date: '1 Jan 1980',
    on: '2026-11-03',
    in_days: 2,
    place: null,
    place_text: null,
    years: 46,
    people,
    ended,
    approx: null,
    month_only: false,
  }) as unknown as Upcoming

describe('who a wedding anniversary names', () => {
  it('says one surname for a couple who share it', () => {
    expect(upcomingText(date('anniversary', [mykola, liudmyla]))).toBe(
      'Mykola and Liudmyla Hrytsenko: 46 years married',
    )
  })
  it('says both surnames when they differ', () => {
    expect(upcomingText(date('anniversary', [mykola, hanna]))).toBe(
      'Mykola Hrytsenko and Hanna Koval: 46 years married',
    )
    expect(upcomingText(date('anniversary', [mykola, hanna], true))).toBe(
      'Mykola Hrytsenko and Hanna Koval married 46 years ago',
    )
  })
  it('does not lend one partner’s surname to the other', () => {
    expect(upcomingText(date('anniversary', [mykola, noSurname]))).toBe(
      'Mykola Hrytsenko and Oryna: 46 years married',
    )
  })
  it('names one known partner in full', () => {
    expect(upcomingText(date('anniversary', [hanna]))).toBe('Hanna Koval: 46 years married')
  })
})

describe('the couple’s mini profile', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  function setPointer(canHover: boolean) {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: canHover && /hover: hover/.test(query),
      media: query,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }))
  }

  beforeEach(() => {
    document.body.innerHTML = ''
    vi.useFakeTimers()
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async () => new Response(new Blob(['x'])))
    setActivePinia(createPinia())
    setPointer(true)
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  async function show(items: Upcoming[]) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:all(.*)', component: { template: '<p />' } }],
    })
    await router.push('/')
    wrapper = mount(UpcomingRows, {
      props: { items },
      global: { plugins: [router] },
      attachTo: document.body,
    })
    await flushPromises()
  }
  const rowEl = (index = 0) =>
    document.body.querySelectorAll<HTMLElement>('.inator-interactive-row')[index]!
  const rowLink = (index = 0) => rowEl(index).querySelector<HTMLAnchorElement>('a')!
  const profile = () => document.body.querySelector<HTMLElement>('.upcoming-profile')
  // A closing popover stays in the DOM for its leave transition, which happy-dom never ends.
  const popoverShown = () => wrapper!.findComponent(NPopover).props('show')
  const names = () => [...(profile()?.querySelectorAll<HTMLAnchorElement>('a') ?? [])]
  async function wait(ms: number) {
    await vi.advanceTimersByTimeAsync(ms)
    await flushPromises()
  }
  async function hover(element: Element) {
    element.dispatchEvent(new MouseEvent('mouseenter'))
    await wait(400)
  }
  async function press(element: HTMLElement, key: string, shiftKey = false) {
    const event = new KeyboardEvent('keydown', { key, shiftKey, bubbles: true, cancelable: true })
    element.dispatchEvent(event)
    await wait(0)
    return event
  }

  it('shows both on hovering the row: full name with patronymic, lifespan, a link each', async () => {
    await show([date('anniversary', [mykola, hanna])])
    expect(profile()).toBeNull()
    await hover(rowEl())
    const text = profile()!.textContent!
    expect(text).toContain('Mykola Petrovych Hrytsenko')
    expect(text).toContain('b. 1952')
    expect(text).toContain('Hanna Olehivna Koval')
    expect(text).toContain('b. 1984')
    expect(names().map((link) => link.getAttribute('href'))).toEqual(['/people/m', '/people/h'])
    expect(profile()!.querySelectorAll('.fam-portrait, img, svg').length).toBeGreaterThan(0)
  })

  it('nests no link in the row’s link', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    expect(rowLink().querySelector('a, button')).toBeNull()
    expect(rowLink().contains(profile())).toBe(false)
  })

  it('stays while the pointer goes from the row to the profile, and goes after it', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    rowEl().dispatchEvent(new MouseEvent('mouseleave'))
    await wait(50)
    profile()!.dispatchEvent(new MouseEvent('mouseenter'))
    await wait(400)
    expect(profile()).not.toBeNull()
    profile()!.dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(popoverShown()).toBe(false)
  })

  it('does not open for a pointer just passing over the row', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowEl().dispatchEvent(new MouseEvent('mouseenter'))
    await wait(100)
    rowEl().dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(profile()).toBeNull()
  })

  it('walks the keyboard from the row through the names to what follows', async () => {
    await show([
      date('anniversary', [mykola, hanna]),
      date('anniversary', [mykola, liudmyla], false, 'e2'),
    ])
    rowLink().focus()
    await wait(0)
    expect(profile()).not.toBeNull()

    const tab = await press(rowLink(), 'Tab')
    expect(tab.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(names()[0])

    // Back from the first name: the row.
    const back = await press(names()[0]!, 'Tab', true)
    expect(back.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(rowLink())

    await press(rowLink(), 'Tab')
    names()[1]!.focus()
    await wait(0)
    // Past the last name: from the row, where the browser's own Tab goes on to the next row.
    const past = await press(names()[1]!, 'Tab')
    expect(past.defaultPrevented).toBe(false)
    expect(document.activeElement).toBe(rowLink())
  })

  it('goes on Escape, wherever the focus is', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    await press(rowLink(), 'Tab')
    expect(document.activeElement).toBe(names()[0])
    await press(names()[0]!, 'Escape')
    await wait(400)
    expect(document.activeElement).toBe(rowLink())
    expect(popoverShown()).toBe(false)
  })

  it('leaves a row that names one person as it was', async () => {
    await show([date('birthday', [mykola])])
    await hover(rowEl())
    expect(profile()).toBeNull()
    rowLink().focus()
    await wait(0)
    expect(profile()).toBeNull()
  })

  it('has none where nothing can hover: the phone reads the row', async () => {
    setPointer(false)
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    rowLink().focus()
    await wait(0)
    expect(profile()).toBeNull()
    expect(rowEl().textContent).toContain('Mykola Hrytsenko and Hanna Koval: 46 years married')
  })
})
