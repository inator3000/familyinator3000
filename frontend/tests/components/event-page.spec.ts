import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  globalThis.URL.createObjectURL = () => 'blob:picture'
  globalThis.URL.revokeObjectURL = () => {}
  return { fetcher }
})

import { ModalCard } from '@inator/ui-kit'
import { setTokensFromResponse, type User } from '../../src/api/client'
import type { EventPage } from '../../src/api/contracts'
import { useAuthStore } from '../../src/stores/auth'
import EventView from '../../src/views/events/EventView.vue'
import {
  citation,
  dateOf,
  personEvent,
  personRecord,
  sourceRef,
  summary,
} from '../support/proofFixtures'
import { failOnce, tryAgain } from '../support/loadRetry'
import { whileAnImportRuns } from '../support/archiveBusy'
import { device, expectNoTooltip, expectTooltip } from '../support/tooltips'
import { path } from '../support/sources'

const STAMP = '2026-10-19T00:00:00Z'
const MARRIAGE = '01a1556d-e000-7000-8000-0000000000e1'
const FAMILY = '01a1556d-f000-7000-8000-0000000000f1'
const TARAS = '01a1556d-b000-7000-8000-0000000000b1'
const OLENA = '01a1556d-b000-7000-8000-0000000000b2'
const WITNESS_1 = '01a1556d-b000-7000-8000-0000000000b3'
const WITNESS_2 = '01a1556d-b000-7000-8000-0000000000b4'
const PLACE = '01a1556d-a000-7000-8000-0000000000a1'
const PHOTOS = [
  '01a1556d-0000-7000-8000-00000000aa01',
  '01a1556d-0000-7000-8000-00000000aa02',
  '01a1556d-0000-7000-8000-00000000aa03',
]
const TITLES = ['Wedding at the church gate', 'Marriage record, p. 12', 'The rings']

const BOOK = sourceRef(1, 'Metric book, St Nicholas church, Verbivka, 1931', 'church_record')
const LETTER = sourceRef(2, 'Letter from Olena to her sister', 'letter')

const picture = (id: string, title: string, position: number) => ({
  id,
  kind: 'photo' as const,
  title,
  date: null,
  place: null,
  content_type: 'image/jpeg',
  width: 2400,
  height: 1600,
  thumbnail_url: `/api/media/${id}/thumbnail`,
  preview_url: `/api/media/${id}/preview`,
  file_url: `/api/media/${id}/file`,
  link_id: `link-${id}`,
  position,
  region: null,
})

function marriage(fields: Partial<EventPage> = {}): EventPage {
  return {
    id: MARRIAGE,
    type: 'marriage',
    custom_type: null,
    label: 'Marriage',
    date: dateOf(1931, '14 Feb 1931'),
    place: {
      id: PLACE,
      type: 'building',
      name: 'Sadova street 4',
      name_today: 'Sadova street 4',
      name_then: 'Sadova street 4, Verbivka, Zolotonosha povit',
      name_now: 'Sadova street 4, Verbivka, Zolotonosha raion',
    },
    place_text: null,
    description: null,
    note: 'The bride’s brother kept the licence.',
    participants: [
      {
        person_id: null,
        family_id: FAMILY,
        role: 'principal',
        position: 0,
        display_name: 'Taras Melnyk & Olena Bondar',
        preferred: true,
      },
      {
        person_id: WITNESS_1,
        family_id: null,
        role: 'witness',
        position: 1,
        display_name: 'Ivan Hrytsenko',
        preferred: false,
      },
      {
        person_id: WITNESS_2,
        family_id: null,
        role: 'witness',
        position: 2,
        display_name: 'Marta Hrytsenko',
        preferred: false,
      },
    ],
    citations: [
      citation(BOOK, {
        page: 'p. 12, no. 3',
        quality: 'primary',
        excerpt: 'Married: Taras Melnyk and Olena Bondar',
      }),
      citation(LETTER, { note: 'Mentions the wedding in passing' }),
    ],
    proof: 'confirmed',
    media: PHOTOS.map((id, index) => picture(id, TITLES[index]!, index)),
    created_at: STAMP,
    updated_at: STAMP,
    families: [
      {
        id: FAMILY,
        partners: [
          summary({ id: TARAS, display_name: 'Taras Melnyk', lifespan: '1905–1979' }),
          summary({ id: OLENA, display_name: 'Olena Bondar', lifespan: '1909–1990' }),
        ],
      },
    ],
    ...fields,
  } as EventPage
}

let record: EventPage | null
const opened: string[] = []

const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
function signIn() {
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'misaka',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'owner' }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
}

const taras = () =>
  personRecord({
    id: TARAS,
    display_name: 'Taras Melnyk',
    events: [
      personEvent({
        id: MARRIAGE,
        type: 'marriage',
        family: { id: FAMILY, partner_id: OLENA, partner_name: 'Olena Bondar' },
      }),
    ],
  })

const card = (title: string) =>
  [...document.body.querySelectorAll<HTMLElement>('.inator-page-card')].find(
    (element) => element.querySelector('.inator-section-header__title')?.textContent === title,
  )!

describe('Event page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    document.body.innerHTML = ''
    record = marriage()
    opened.length = 0
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const at = path(input)
      if (at === `/events/${MARRIAGE}`)
        return record
          ? Response.json(record)
          : Response.json(
              { detail: { code: 'event.not_found', message: 'Event not found' } },
              { status: 404 },
            )
      if (at === `/people/${TARAS}`) return Response.json(taras())
      const media = /^\/media\/([^/]+)$/.exec(at)
      if (media) {
        opened.push(media[1]!)
        const index = PHOTOS.indexOf(media[1]!)
        return Response.json({
          ...picture(media[1]!, TITLES[index]!, index),
          links: [],
          created_at: STAMP,
          description: null,
          file_name: 'x.jpg',
          size_bytes: 1,
          uploaded_by: null,
          portraits: [],
          updated_at: STAMP,
        })
      }
      if (at.startsWith('/media/')) return new Response(new Blob(['x']))
      return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    signIn()
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/events/:id', component: EventView },
        { path: '/:any(.*)*', component: { template: '<p>elsewhere</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit() {
    await router.push(`/events/${MARRIAGE}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the event could not be loaded, and shows it after', async () => {
    failOnce(mocks.fetcher, `/events/${MARRIAGE}`)
    await visit()
    expect(document.body.querySelector('h1')).toBeNull()
    await tryAgain()
    expect(document.body.querySelector('h1')?.textContent?.trim()).toBe('Marriage')
  })

  it('shows the date, the place then and now, and who it is about', async () => {
    await visit()

    expect(document.body.querySelector('h1')?.textContent?.trim()).toBe('Marriage')
    const head = document.body.querySelector('.event-head__details')!.textContent ?? ''
    expect(head).toContain('14 Feb 1931')
    expect(head).toContain('Sadova street 4, Verbivka, Zolotonosha povit')
    expect(head).toContain('now: … Zolotonosha raion')
    const place = document.body.querySelector('.event-head__details a')
    expect(place?.getAttribute('href')).toBe(`/places/${PLACE}`)
  })

  it('names both partners of a marriage and its witnesses with their roles', async () => {
    await visit()

    const rows = [...card('People').querySelectorAll('li')].map((row) => ({
      name: row.querySelector('.event-person__name > :first-child')?.textContent?.trim(),
      life: row.querySelector('.event-person__life')?.textContent?.trim(),
      href: row.querySelector('a')?.getAttribute('href'),
      role: row.querySelector('.event-person__role')?.textContent?.trim(),
    }))
    expect(rows).toEqual([
      { name: 'Taras Melnyk', life: '1905–1979', href: `/people/${TARAS}`, role: 'Partner' },
      { name: 'Olena Bondar', life: '1909–1990', href: `/people/${OLENA}`, role: 'Partner' },
      { name: 'Ivan Hrytsenko', life: undefined, href: `/people/${WITNESS_1}`, role: 'Witness' },
      { name: 'Marta Hrytsenko', life: undefined, href: `/people/${WITNESS_2}`, role: 'Witness' },
    ])
  })

  it('lists each source with its citation, linked to the source page', async () => {
    await visit()

    const items = [...card('Sources').querySelectorAll('li')]
    expect(items).toHaveLength(2)
    expect(items[0]!.querySelector('a')?.getAttribute('href')).toBe(`/sources/${BOOK.id}`)
    expect(items[0]!.textContent).toContain('S1')
    expect(items[0]!.textContent).toContain('p. 12, no. 3 · Primary')
    expect(items[0]!.querySelector('blockquote')?.textContent).toBe(
      'Married: Taras Melnyk and Olena Bondar',
    )
    expect(items[1]!.querySelector('a')?.getAttribute('href')).toBe(`/sources/${LETTER.id}`)
    expect(items[1]!.textContent).toContain('Mentions the wedding in passing')
  })

  it('shows every photo and opens the viewer on the one tapped', async () => {
    await visit()

    const tiles = [...card('Photos & scans').querySelectorAll<HTMLButtonElement>('.fam-tile')]
    expect(tiles.map((tile) => tile.getAttribute('aria-label'))).toEqual([
      'Open Wedding at the church gate, 1 of 3',
      'Open Marriage record, p. 12, 2 of 3',
      'Open The rings, 3 of 3',
    ])
    tiles[1]!.click()
    await flushPromises()

    // The viewer loads the tapped one first and shows its title (the gallery
    // names only the first), then its neighbours ahead of a step.
    expect(opened[0]).toBe(PHOTOS[1])
    expect([...opened].sort()).toEqual([...PHOTOS].sort())
    expect(document.body.textContent).toContain('Marriage record, p. 12')
  })

  it('opens the event form from the pencil', async () => {
    await visit()

    document.body.querySelector<HTMLButtonElement>('button[aria-label="Edit"]')!.click()
    await flushPromises()

    const form = wrapper!
      .findAllComponents(ModalCard)
      .find((modal) => modal.props('title') === 'Edit marriage')
    expect(form?.props('show')).toBe(true)
  })

  it('turns the pencil off while an import runs', async () => {
    await visit()
    await whileAnImportRuns(() => {
      const pencil = document.body.querySelector<HTMLButtonElement>('button[aria-label="Edit"]')!
      expect(pencil.disabled).toBe(true)
    })
  })

  it('turns the pencil into a spinner while the form loads', async () => {
    await visit()
    let answer = (_: Response) => {}
    mocks.fetcher.mockImplementationOnce(
      () => new Promise<Response>((resolve) => (answer = resolve)),
    )
    const pencil = document.body.querySelector<HTMLButtonElement>('button[aria-label="Edit"]')!

    pencil.click()
    await flushPromises()
    expect(pencil.getAttribute('aria-busy')).toBe('true')

    answer(Response.json(taras()))
    await flushPromises()
    expect(pencil.getAttribute('aria-busy')).toBeNull()
  })

  // Misaka 20859: a tap on a phone left the tooltip standing over the page.
  describe('the pencil’s tooltip', () => {
    afterEach(() => vi.unstubAllGlobals())
    const pencil = () => document.body.querySelector('button[aria-label="Edit"]')!

    it('stays away after a tap', async () => {
      device({ hover: false })
      await visit()
      await expectNoTooltip(pencil())
    })

    it('names it to a mouse', async () => {
      device({ hover: true })
      await visit()
      await expectTooltip(pencil(), 'Edit')
    })
  })

  it('says the event is not in the archive when it is missing', async () => {
    record = null
    await visit()

    expect(document.body.textContent).toContain('Not in the archive')
    expect(document.body.querySelector('h1.event-head__title')).toBeNull()
  })
})
