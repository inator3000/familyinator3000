// A viewer reads an archive. The server refuses every change from them, so no page may offer
// one: no button, link or menu item, and no sentence that tells them to add something. Each
// page of the app is opened as a viewer, with records and without, on a desktop and a phone;
// an owner opens the same pages, which shows that the walk does find the actions.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import { router as app } from '../../src/router'
import kovalenko from '../fixtures/kovalenko-mykola-3-2.json'
import { dateOf, personEvent, personRecord, summary } from '../support/proofFixtures'
import { MYKOLA_ID, SOROCHYNTSI, sorochyntsi } from '../support/placesUi'
import { signInAs } from '../support/signIn'
import { path, S1, sourceS1 } from '../support/sources'
import { lifespan, lifespanPage } from '../support/timelineFixtures'
import { device } from '../support/tooltips'

const PERSON = kovalenko.focus_id
const EVENT = '01a1556d-e000-7000-8000-0000000000e1'

/** Mykola with nearly everything the page can ask to fix: two births, a missing mother, a wife
 *  without a marriage, research suggestions, nothing cited. */
function mykola(): Person {
  const birth = personEvent({ type: 'birth', date: dateOf(1921), preferred: true } as never)
  const other = personEvent({ type: 'birth', date: dateOf(1923), preferred: false } as never)
  return {
    ...personRecord({ id: PERSON }),
    events: [birth, other],
    conflicts: ['birth'],
    missing_parents: { family_id: null, missing: 2, father: true, mother: true },
    suggestions: [
      { key: 'death', kind: 'death' },
      { key: 'parents', kind: 'parents' },
      { key: 'photo', kind: 'photo', photo: 'none' },
    ],
    relatives: {
      parents: [],
      families: [
        {
          family_id: '01a1556d-f000-7000-8000-000000000001',
          kind: 'married',
          partner: summary({ display_name: 'Hanna Kovalenko', sex: 'female' }),
          marriage: null,
          divorce: null,
          ended: false,
          children: [],
          stepchildren: [],
          citations: [],
        },
      ],
      siblings: [],
      step_parents: [],
    },
    sources: [],
    media: [],
  } as unknown as Person
}

const photo = {
  id: '01a1556d-0000-7000-8000-00000000aa01',
  kind: 'photo',
  title: 'Wedding at the church gate',
  date: null,
  place: null,
  content_type: 'image/jpeg',
  width: 800,
  height: 600,
  thumbnail_url: '/api/media/x/thumbnail',
  preview_url: '/api/media/x/preview',
  file_url: '/api/media/x/file',
  links: [],
  portraits: [],
}
const rows = (items: unknown[]) => ({
  items,
  total: items.length,
  has_more: false,
  next_cursor: null,
  off_types: [],
})
const NOTHING_TO_DO = {
  missing_parents: 0,
  with_conflicts: 0,
  possible_duplicates: 0,
  unsourced_facts: 0,
  unsourced_people: 0,
  without_birth_date: 0,
  without_death: 0,
  photo: 0,
  names_to_add: 0,
  sex_unknown: 0,
}

/** The archive's answers: with one of each record, or with nothing in it. */
function answer(route: string, full: boolean): unknown {
  const someone = summary({ id: PERSON, display_name: 'Mykola Kovalenko' })
  const place = sorochyntsi({ parents: [], events: 0, people: 0, people_here: [], events_here: [] })
  if (route === '/dashboard')
    return {
      today: '2026-12-22',
      totals: {
        people: full ? 1 : 0,
        families: 0,
        events: 0,
        living: 0,
        generations: 1,
        sources: 0,
        first_birth_year: null,
        last_birth_year: null,
      },
      research: full ? { ...NOTHING_TO_DO, missing_parents: 1, sex_unknown: 1 } : NOTHING_TO_DO,
      home: full ? { person: someone, parents: 0, partners: 1, children: 0 } : null,
      coverage: [],
      recent: full ? [{ person: someone, updated_at: '2026-12-20T10:00:00Z' }] : [],
    }
  if (route === '/tree')
    return full
      ? {
          ...kovalenko,
          mode: 'family',
          total: kovalenko.people.length,
          // The diagram on his page has a place for his parents.
          missing_parents: [{ person_id: PERSON, family_id: null, missing: 2, direct: true }],
        }
      : {
          ...kovalenko,
          focus_id: null,
          home_id: null,
          people: [],
          families: [],
          missing_parents: [],
          more_up: [],
          more_down: [],
          total: 0,
        }
  if (route === '/me/tree-settings') return { mode: 'all', newer_on_top: true, family_sides: true }
  if (route === '/me/home-person') return { person: null }
  if (route === `/people/${PERSON}`) return mykola()
  if (route === '/people') return rows(full ? [someone] : [])
  if (route === '/places') return rows(full ? [place] : [])
  if (route === `/places/${SOROCHYNTSI}`) return place
  if (route === '/sources') return rows(full ? [sourceS1()] : [])
  if (route === `/sources/${S1}`) return sourceS1({ shows: [], citations: 0, media: [] })
  if (route === '/media') return rows(full ? [photo] : [])
  if (route === `/events/${EVENT}`)
    return {
      ...personEvent({ type: 'burial', id: EVENT }),
      participants: [
        {
          person_id: PERSON,
          family_id: null,
          role: 'principal',
          position: 0,
          display_name: 'Mykola Kovalenko',
          preferred: true,
        },
      ],
      families: [],
      citations: [],
      media: [],
    }
  if (route === '/map/places')
    return {
      tiles: { url: 'https://tiles.example.test/{z}/{x}/{y}.png', attribution: '' },
      places: [],
      photos: [],
      without_coordinates: 0,
    }
  if (route === '/timeline/people')
    return full
      ? lifespanPage(someone, [lifespan('Mykola', 0, { year: 1921 }, null)])
      : lifespanPage(null, [])
  return rows([])
}

/** The pages by their route in src/router.ts; one that is missing here fails the first test. */
const ADDRESS: Record<string, string> = {
  '/': '/',
  '/people': '/people',
  '/people/:id([0-9a-fA-F-]{36})': `/people/${PERSON}`,
  '/places': '/places',
  '/places/:id([0-9a-fA-F-]{36})': `/places/${SOROCHYNTSI}`,
  '/sources': '/sources',
  '/sources/:id([0-9a-fA-F-]{36})': `/sources/${S1}`,
  '/events/:id([0-9a-fA-F-]{36})': `/events/${EVENT}`,
  '/map': '/map',
  '/photos': '/photos',
  '/timeline': '/timeline?scope=ancestors',
  '/tree': `/tree?focus=${PERSON}`,
}
const RECORD_PAGES = ['/people/:id', '/places/:id', '/sources/:id', '/events/:id']
/** Dialogs over a page (Settings, joining) have specs of their own; the last is «Not found». */
const NOT_PAGES = /^\/(settings|join|:pathMatch)/

const pages = app
  .getRoutes()
  .filter((route) => route.meta.requiresAuth && !route.redirect && !NOT_PAGES.test(route.path))
  .map((route) => route.path)

const CHANGES =
  /^(add|new|edit|delete|merge|import|upload|make preferred|unlink|link to|cite|undo|set (as|sex)|remove|rename|invite|compare|not (needed|a duplicate)|keep unknown|male|female|research & edit)\b/i
const INVITES = /\b(add|edit|import|upload|cite|pick)\b/i
/** The viewer's own Close family and Home person, which are theirs to change. */
const OWN = /^((add to|remove from) close family|set as home person)$/i

let wrapper: ReturnType<typeof mount> | null = null

async function open(address: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: app.getRoutes().filter((route) => pages.includes(route.path)) as RouteRecordRaw[],
  })
  await router.push(address)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  // The page's own chunk, then its data.
  await vi.waitFor(async () => {
    await flushPromises()
    if (!wrapper?.find('h1, h2, [class*="empty"]').exists()) throw new Error('not drawn yet')
  })
  await flushPromises()
}

const nameOf = (element: Element) =>
  (element.getAttribute('aria-label') || element.textContent || '').replace(/\s+/g, ' ').trim()

/** What the page offers to change, its «…» menus opened. */
async function offered(): Promise<string[]> {
  const found = new Set<string>()
  const read = () => {
    for (const element of document.body.querySelectorAll('button, a[href], [role="menuitem"]')) {
      // A closed form is not on the page.
      if (element.closest('dialog:not([open])')) continue
      const name = nameOf(element)
      if (CHANGES.test(name) && !OWN.test(name)) found.add(name)
    }
  }
  read()
  for (const menu of wrapper!.element.parentElement!.querySelectorAll<HTMLElement>(
    'button[aria-haspopup="menu"]',
  )) {
    menu.click()
    await flushPromises()
    read()
    menu.click()
    await flushPromises()
  }
  return [...found]
}

/** Sentences outside the controls that tell the reader to change something. */
function invitations(): string[] {
  const texts = [...document.body.querySelectorAll('p, .fam-row-sub, [class*="empty"]')].filter(
    (element) => !element.closest('dialog:not([open])'),
  )
  return [...new Set(texts.map(nameOf))].filter((text) => INVITES.test(text))
}

beforeEach(() => {
  document.body.innerHTML = ''
  localStorage.clear()
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.unstubAllGlobals()
})

function serve(full: boolean) {
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) =>
    Response.json(answer(path(input), full)),
  )
}

const WIDTHS = [
  ['a desktop', false],
  ['a phone', true],
] as const

describe('the pages of an archive', () => {
  it('are all in this walk', () => {
    expect(pages.filter((page) => !ADDRESS[page])).toEqual([])
    expect(pages.length).toBeGreaterThan(8)
  })

  for (const [name, narrow] of WIDTHS)
    for (const page of pages) {
      const isRecord = RECORD_PAGES.some((one) => page.startsWith(one))
      for (const full of isRecord ? [true] : [true, false])
        it(`offer a viewer nothing to change: ${page}, ${full ? 'with records' : 'empty'}, on ${name}`, async () => {
          device({ hover: !narrow, narrow })
          serve(full)
          signInAs('viewer')
          await open(ADDRESS[page]!)

          expect(await offered()).toEqual([])
          expect(invitations().join('\n')).toBe('')
        })
    }

  // The Map only shows; the Timeline names what to add in a sentence.
  for (const page of pages.filter((one) => !['/map', '/timeline'].includes(one)))
    it(`offer an owner their actions: ${page}`, async () => {
      device({ hover: true })
      serve(true)
      signInAs('owner')
      await open(ADDRESS[page]!)

      expect((await offered()).length).toBeGreaterThan(0)
    })
})

describe('what an owner finds, as the walk above needs it', () => {
  it('has the research suggestions and the place for the parents on a person', async () => {
    device({ hover: true })
    serve(true)
    signInAs('owner')
    await open(ADDRESS['/people/:id([0-9a-fA-F-]{36})']!)

    expect(document.body.querySelector('#person-suggestions')?.textContent).toContain('Add death')
    expect(document.body.querySelector('.fam-diagram [aria-label^="Add "]')).not.toBeNull()
  })
})

describe('the Add button of a list', () => {
  /** On the page itself, not in a form that is closed. */
  const adding = (label: string) =>
    [...document.body.querySelectorAll('button')].filter(
      (button) => !button.closest('dialog') && nameOf(button) === label,
    )

  it.each([
    ['/people', 'Add person', '?q=nobody'],
    ['/places', 'Add place', '?q=nowhere'],
    ['/sources', 'Add source', '?q=nothing'],
    ['/photos', 'Upload', '?q=nothing'],
    ['/', 'Add person', ''],
  ])('is on an empty page once: %s', async (page, label, search) => {
    device({ hover: false, narrow: true })
    serve(false)
    signInAs('owner')
    await open(page)
    expect(adding(label)).toHaveLength(1)
    if (!search) return

    // A search that finds nothing is no empty archive: the header keeps the button.
    wrapper!.unmount()
    await open(page + search)
    expect(adding(label)).toHaveLength(1)
    expect(document.body.querySelector('[class*="empty"]')?.textContent).not.toContain(label)
  })
})

describe('an address that opens a form', () => {
  it.each([
    ['the import on People', '/people?import=1'],
    ["a suggestion's form on a person", `/people/${PERSON}?suggest=parents`],
  ])('opens nothing for a viewer: %s', async (_name, address) => {
    device({ hover: true })
    serve(true)
    signInAs('viewer')
    await open(address)

    expect(document.body.querySelector('dialog[open]')).toBeNull()
  })
})
