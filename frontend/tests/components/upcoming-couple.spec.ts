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

import type { Upcoming } from '../../src/api/contracts'
import UpcomingRows from '../../src/components/UpcomingRows.vue'
import { upcomingText } from '../../src/lib/upcoming'
import { summary } from '../support/proofFixtures'

// A wedding anniversary shows the couple's full names and mini profile on hover: by the
// given names alone it is hard to tell who.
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
  it('names by what is known when a partner has no given name or neither has a surname', () => {
    const noGiven = {
      ...person('k', '', '', 'Koval', ''),
      given: null,
      display_name: 'Koval',
    } as unknown as Upcoming['people'][number]
    expect(upcomingText(date('anniversary', [noGiven, hanna]))).toBe(
      'Koval and Hanna Koval: 46 years married',
    )
    const musii = person('u', 'Musii', '', null, '')
    expect(upcomingText(date('anniversary', [musii, noSurname]))).toBe(
      'Musii and Oryna: 46 years married',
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
  const rowEl = (index = 0) => document.body.querySelectorAll<HTMLElement>('.ik-row')[index]!
  const rowLink = (index = 0) => rowEl(index).querySelector<HTMLAnchorElement>('a')!
  it.each([true, false])(
    'keeps focus on the remaining twin when filtered (grouped: %s)',
    async (grouped) => {
      const first = date('birthday', [mykola])
      const second = date('birthday', [liudmyla])
      await show([first, second])
      await wrapper!.setProps({ grouped })
      expect(rowEl(0).textContent).toContain('Mykola')
      expect(rowEl(1).textContent).toContain('Liudmyla')
      rowLink(1).focus()
      await wrapper!.setProps({ items: [second] })
      expect(rowEl().textContent).toContain('Liudmyla')
      expect(document.activeElement).toBe(rowLink())
    },
  )

  const profile = () => document.body.querySelector<HTMLElement>('.upcoming-profile')
  // The profile is drawn only while it is shown.
  const popoverShown = (index = 0) => {
    const title = rowEl(index).querySelector('.fam-row-title')?.textContent?.trim()
    return [...document.body.querySelectorAll('.upcoming-profile')].some(
      (shown) => shown.getAttribute('aria-label') === title,
    )
  }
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
    expect(popoverShown()).toBe(true)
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
    // A link before the rows, and an unreachable one right after the first row's: neither is next.
    const before = document.createElement('a')
    before.href = '/before'
    document.body.prepend(before)
    await show([
      date('anniversary', [mykola, hanna]),
      date('anniversary', [mykola, liudmyla], false, 'e2'),
    ])
    const hidden = document.createElement('a')
    hidden.href = '/hidden'
    hidden.hidden = true
    const inert = document.createElement('div')
    inert.inert = true
    inert.innerHTML = '<a href="/inert">inert</a>'
    const gone = document.createElement('a')
    gone.href = '/gone'
    gone.style.display = 'none'
    rowEl(0).after(hidden, inert, gone)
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
    // Past the last name: on to the next row, past the profile at the end of the body.
    const past = await press(names()[1]!, 'Tab')
    expect(past.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(rowLink(1))
    expect(popoverShown(0)).toBe(false)
  })

  // A profile after its row in the DOM put the browser's Tab from the row back into the names.
  it('stands outside the rows, so the browser’s Tab from a row goes on to the next row', async () => {
    await show([date('anniversary', [mykola, hanna]), date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    expect(profile()!.parentElement).toBe(document.body)
    expect(rowEl(0).parentElement!.contains(profile())).toBe(false)
  })

  // The last row with nothing after it, and the profile last in the body: Tab
  // must not go round its names for ever.
  // Left standing for its close delay, the profile took a quick second Tab back in.
  it('closes at once when Tab goes from the last name to what follows the row', async () => {
    await show([date('anniversary', [mykola, hanna])])
    const after = document.createElement('a')
    after.href = '/after'
    rowEl(0).after(after)
    rowLink().focus()
    await wait(0)
    await press(rowLink(), 'Tab')
    names()[1]!.focus()
    await wait(0)
    const past = await press(names()[1]!, 'Tab')
    expect(past.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(after)
    expect(popoverShown()).toBe(false)
  })

  it('lets Tab leave the page from the last name when nothing follows the row', async () => {
    await show([date('anniversary', [mykola, hanna])])
    // A link after the row that cannot take the focus counts as nothing.
    const dead = document.createElement('a')
    dead.href = '/dead'
    dead.focus = () => {}
    document.body.append(dead)
    rowLink().focus()
    await wait(0)
    await press(rowLink(), 'Tab')
    names()[1]!.focus()
    await wait(0)
    const past = await press(names()[1]!, 'Tab')
    expect(past.defaultPrevented).toBe(false)
    expect(popoverShown()).toBe(false)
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

  it('goes on Escape with the focus on the row', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    expect(popoverShown()).toBe(true)
    await press(rowLink(), 'Escape')
    expect(popoverShown()).toBe(false)
  })

  it('goes on Escape when the pointer opened it and the focus is elsewhere', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    expect(popoverShown()).toBe(true)
    await press(document.body, 'Escape')
    expect(popoverShown()).toBe(false)
  })

  it('leaves the names out of a walk back from the row', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    const back = await press(rowLink(), 'Tab', true)
    expect(back.defaultPrevented).toBe(false)
  })

  it('goes when the focus leaves the row', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    rowLink().blur()
    await wait(400)
    expect(popoverShown()).toBe(false)
  })

  it('stays for the keyboard when the pointer leaves, on the row and on a name', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    rowEl().dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(popoverShown()).toBe(true)
    await press(rowLink(), 'Tab')
    expect(document.activeElement).toBe(names()[0])
    profile()!.dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(popoverShown()).toBe(true)
    expect(document.activeElement).toBe(names()[0])
  })

  it('walks back to the row from a profile the pointer opened', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    names()[0]!.focus()
    await wait(0)
    await press(names()[0]!, 'Tab', true)
    expect(document.activeElement).toBe(rowLink())
  })

  it('stays when another tab or window takes the focus from a name', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    await press(rowLink(), 'Tab')
    vi.spyOn(document, 'hasFocus').mockReturnValue(false)
    names()[0]!.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: null }))
    await wait(400)
    vi.restoreAllMocks()
    expect(popoverShown()).toBe(true)
    expect(document.activeElement).toBe(names()[0])
  })

  it('holds a profile the pointer opened once a name has the focus', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    names()[0]!.focus()
    await wait(0)
    profile()!.dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(popoverShown()).toBe(true)
  })

  it('holds nothing for a mouse press on a name: it follows the pointer', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    const name = names()[0]!
    name.matches = () => false
    rowLink().matches = () => false
    name.focus()
    await wait(0)
    profile()!.dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(popoverShown()).toBe(false)
    // The name goes with the profile; Tab goes on from the row.
    expect(document.activeElement).toBe(rowLink())
  })

  it('stays closed when the row it hands the focus to shows a focus ring', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    const name = names()[0]!
    name.matches = () => false
    name.focus()
    await wait(0)
    profile()!.dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(document.activeElement).toBe(rowLink())
    expect(popoverShown()).toBe(false)
  })

  it('goes when the focus leaves a name for nothing', async () => {
    await show([date('anniversary', [mykola, hanna])])
    rowLink().focus()
    await wait(0)
    await press(rowLink(), 'Tab')
    names()[0]!.blur()
    await wait(400)
    expect(popoverShown()).toBe(false)
  })

  it('takes no hold for a focused row that names one person', async () => {
    await show([date('birthday', [mykola]), date('anniversary', [mykola, hanna], false, 'e2')])
    rowLink(0).focus()
    await wait(0)
    await hover(rowEl(1))
    expect(popoverShown(1)).toBe(true)
  })

  it('opens the next row’s when the keyboard walks on from one row', async () => {
    await show([
      date('anniversary', [mykola, hanna]),
      date('anniversary', [mykola, liudmyla], false, 'e2'),
    ])
    rowLink(0).focus()
    await wait(0)
    rowLink(1).focus()
    await wait(400)
    expect(popoverShown(0)).toBe(false)
    expect(popoverShown(1)).toBe(true)
  })

  it('lets another row open after Escape', async () => {
    await show([
      date('anniversary', [mykola, hanna]),
      date('anniversary', [mykola, liudmyla], false, 'e2'),
    ])
    rowLink(0).focus()
    await wait(0)
    await press(rowLink(0), 'Escape')
    await hover(rowEl(1))
    expect(popoverShown(1)).toBe(true)
  })

  it('holds nothing for a mouse press on the row: it follows the pointer', async () => {
    await show([date('anniversary', [mykola, hanna])])
    await hover(rowEl())
    const link = rowLink()
    link.matches = () => false
    link.focus()
    await wait(0)
    rowEl().dispatchEvent(new MouseEvent('mouseleave'))
    await wait(400)
    expect(popoverShown()).toBe(false)
  })

  it('shows one profile at a time: the keyboard’s stays, a pointer’s gives way', async () => {
    await show([
      date('anniversary', [mykola, hanna]),
      date('anniversary', [mykola, liudmyla], false, 'e2'),
    ])
    rowLink(0).focus()
    await wait(0)
    await hover(rowEl(1))
    expect(popoverShown(0)).toBe(true)
    expect(popoverShown(1)).toBe(false)

    rowLink(0).blur()
    await wait(400)
    await hover(rowEl(1))
    expect(popoverShown(1)).toBe(true)
    rowLink(0).focus()
    await wait(0)
    expect(popoverShown(0)).toBe(true)
    expect(popoverShown(1)).toBe(false)
  })

  it('shows the partner’s portrait', async () => {
    const withPortrait = {
      ...hanna,
      portrait_url: '/api/media/m.webp',
    } as unknown as Upcoming['people'][number]
    await show([date('anniversary', [mykola, withPortrait])])
    await hover(rowEl())
    const asked = mocks.fetcher.mock.calls.map(([request]) => String(request.url ?? request))
    expect(asked.some((url) => url.includes('/api/media/m.webp'))).toBe(true)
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
