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

import { FileDropzone, Modal } from '@inator3000/ui-kit/v2'
import { uploadToken } from '../support/uploadToken'
import { setTokensFromResponse, type User } from '../../src/api/client'
import type { MediaSummary, PlaceMerged, PlaceRecord } from '../../src/api/contracts'
import MediaViewer from '../../src/components/MediaViewer.vue'
import { useAuthStore } from '../../src/stores/auth'
import PlaceView from '../../src/views/places/PlaceView.vue'
import {
  MYKOLA_ID,
  MYRHOROD_RAION,
  MYRHOROD_UYEZD,
  POLTAVA,
  placeRows,
  SOROCHYNTSI,
  sorochyntsi,
} from '../support/placesUi'
import { failOnce, tryAgain } from '../support/loadRetry'
import { whileAnImportRuns } from '../support/archiveBusy'
import { device } from '../support/tooltips'
import { path, requests } from '../support/sources'
import { signInAs } from '../support/signIn'

let record: PlaceRecord
let photos: MediaSummary[]

const WORKSPACE = '01a1566f-0000-7000-8000-0000000000f0'
const HOUSE = '01a1566f-0000-7000-8000-0000000000c9'

// A photo of the village itself, a scan made at a house inside it.
function photo(id: string, title: string, at: string, fields: Partial<MediaSummary> = {}) {
  return {
    id,
    kind: 'photo',
    title,
    date: null,
    place: { id: at, name: title, full_name: title, current_name: null },
    content_type: 'image/jpeg',
    width: 1200,
    height: 900,
    thumbnail_url: null,
    preview_url: null,
    file_url: `/api/media/${id}/file`,
    links: [],
    created_at: '2026-10-20T00:00:00Z',
    ...fields,
  } as unknown as MediaSummary
}
let deleteReply: () => Response | Promise<Response>
let mergeReply: () => Response | Promise<Response>
let previewReply: () => Response | Promise<Response>

const sent = (method: string, route: string) =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )

// A button by its name: its text, or the aria-label of an icon-only one.
function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => (b.getAttribute('aria-label') ?? b.textContent?.replace(/\s+/g, ' ').trim()) === label,
  )
}

const modalText = () =>
  [...document.body.querySelectorAll('dialog[open]')]
    .map((modal) => modal.textContent ?? '')
    .join(' ')

const unused = () =>
  sorochyntsi({ events: 0, people: 0, children: 0, child_places: [], people_here: [], sources: [] })

const poltava = () =>
  sorochyntsi({ id: POLTAVA, name: 'Poltava', full_name: 'Poltava, Poltava oblast' })

/** Poltava after the merge (or as it would be), with what moved. */
const merged = (changes: Partial<PlaceMerged> = {}): PlaceMerged => ({
  ...poltava(),
  moved_names: 2,
  moved_parents: 0,
  moved_events: 4,
  moved_sources: 1,
  moved_media: 3,
  moved_children: 1,
  kept_once: 2,
  note_result: 'joined',
  coordinates_result: 'kept',
  ...changes,
})

describe('Place page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    record = sorochyntsi()
    photos = [
      photo('01a1566f-0000-7000-8000-0000000000d1', 'The church square, 1910', SOROCHYNTSI),
      photo('01a1566f-0000-7000-8000-0000000000d2', 'Kovalenko house, front', HOUSE, {
        kind: 'scan',
      }),
    ]
    deleteReply = () => Response.json({ ok: true })
    mergeReply = () => Response.json(merged())
    previewReply = () => Response.json(merged())
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const route = path(input)
      const method = init?.method ?? 'GET'
      if (route === '/media' && method === 'GET')
        return Response.json({
          items: photos,
          total: photos.length,
          has_more: false,
          next_cursor: null,
        })
      if (route.startsWith('/media/') && method === 'GET')
        return Response.json({
          ...photos.find((item) => route === `/media/${item.id}`),
          description: null,
          portraits: [],
        })
      if (route === '/places')
        return Response.json({ items: placeRows, total: 3, has_more: false, next_cursor: null })
      if (route.endsWith('/merge')) return mergeReply()
      if (route.endsWith('/merge-preview')) return previewReply()
      if (method === 'DELETE') return deleteReply()
      if (route === `/places/${POLTAVA}`) return Response.json(poltava())
      return Response.json(record)
    })
    setActivePinia(createPinia())
    signInAs('owner')
    setTokensFromResponse({ access_token: uploadToken() })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/places', component: { template: '<p>all places</p>' } },
        { path: '/places/:id', component: PlaceView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
        { path: '/sources/:id', component: { template: '<p>source</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit() {
    await router.push(`/places/${SOROCHYNTSI}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  const modal = (title: string) =>
    wrapper!.findAllComponents(Modal).find((card) => card.props('title').startsWith(title))!

  it('shows its names and jurisdictions over time and where it lies today', async () => {
    await visit()
    const text = document.body.textContent ?? ''
    expect(text).toContain('Myrhorod raion, Poltava oblast')
    expect(text).toContain('49.98° N, 33.62° E')
    expect(text).toContain('until 1919')
    expect(text).toContain('from 1919')
    const uyezd = document.body.querySelector(`a[href="/places/${MYRHOROD_UYEZD}"]`)
    expect(uyezd?.textContent).toBe('Myrhorod uyezd, Poltava gubernia')
  })

  // A failed load showed its message and nothing to do about it.
  it('offers «Try again» when the place could not be loaded, and shows it after', async () => {
    failOnce(mocks.fetcher, `/places/${SOROCHYNTSI}`)
    await visit()
    expect(document.body.textContent).not.toContain('Myrhorod raion, Poltava oblast')
    await tryAgain()
    expect(document.body.textContent).toContain('Myrhorod raion, Poltava oblast')
  })

  // A card by the title of its header.
  const card = (title: string) =>
    [...document.body.querySelectorAll<HTMLElement>('.ik-card')].find(
      (element) =>
        element.querySelector('.ik-card__title, .inator-section-header__title')?.textContent ===
        title,
    )
  const cardTitles = () =>
    [...document.body.querySelectorAll('.ik-card__title, .inator-section-header__title')].map(
      (h) => h.textContent,
    )
  // Each row's text pieces (name, chip, range), one space apart.
  function pieces(element: Node): string[] {
    if (element.nodeType === Node.TEXT_NODE)
      return element.textContent?.trim() ? [element.textContent.trim()] : []
    return [...element.childNodes].flatMap(pieces)
  }
  const rows = (element: Element) =>
    [...element.querySelectorAll('li')].map((li) => pieces(li).join(' '))
  const times = (text: string, part: string) => text.split(part).length - 1

  it('names the card of its jurisdictions "Lies in", the term of the place form', async () => {
    await visit()
    expect(card('Lies in')).toBeDefined()
    expect(cardTitles()).not.toContain('Jurisdictions')
  })

  it('shows one jurisdiction once, with no range when it always held', async () => {
    record = sorochyntsi({
      parents: [{ ...sorochyntsi().parents[1]!, position: 0, valid: null, current: true }],
    })
    await visit()
    const raion = document.body.querySelector(`a[href="/places/${MYRHOROD_RAION}"]`)!
    const lies = raion.closest('.ik-card')!
    expect(rows(lies)).toEqual(['Myrhorod raion, Poltava oblast'])
    expect(times(lies.textContent ?? '', 'Myrhorod raion')).toBe(1)
  })

  it('shows several jurisdictions once each, in time order with their ranges', async () => {
    await visit()
    const raion = document.body.querySelector(`a[href="/places/${MYRHOROD_RAION}"]`)!
    const lies = raion.closest('.ik-card')!
    expect(rows(lies)).toEqual([
      'Myrhorod uyezd, Poltava gubernia until 1923',
      'Myrhorod raion, Poltava oblast Today from 1923',
    ])
    const text = lies.textContent ?? ''
    expect(times(text, 'Myrhorod uyezd')).toBe(1)
    expect(times(text, 'Myrhorod raion')).toBe(1)
  })

  it('shows its note first, right under the header, keeping its line breaks', async () => {
    record = sorochyntsi({ note: 'Built in 1908 by the miller.\nA school from 1921.' })
    await visit()
    expect(cardTitles()[0]).toBe('Note')
    const note = card('Note')!.querySelector('p')!
    expect(note.textContent).toBe('Built in 1908 by the miller.\nA school from 1921.')
  })

  it.each([null, '', ' \n '])('shows no Note card for an empty note (%j)', async (note) => {
    record = sorochyntsi({ note })
    await visit()
    expect(cardTitles()).not.toContain('Note')
    expect(card('Names over time')).toBeDefined()
  })

  // jsdom lays nothing out: the note's own box says how tall it renders and how tall it is cut.
  const sized: string[] = []
  function noteRenders(content: number, box: number) {
    for (const [key, value] of [
      ['scrollHeight', content],
      ['clientHeight', box],
    ] as const) {
      sized.push(key)
      Object.defineProperty(HTMLElement.prototype, key, {
        configurable: true,
        get(this: HTMLElement) {
          return this.id === 'place-note' ? value : 0
        },
      })
    }
  }
  afterEach(() => {
    for (const key of sized.splice(0)) Reflect.deleteProperty(HTMLElement.prototype, key)
  })
  const history = Array.from({ length: 5 }, (_, i) => `Paragraph ${i + 1} of the house.\n`).join(
    '\n',
  )

  it('folds a note cut at six lines, fading it, and unfolds it with More', async () => {
    noteRenders(310, 126)
    record = sorochyntsi({ note: history })
    await visit()
    const note = card('Note')!.querySelector('p')!
    expect(note.classList).toContain('place-note--clipped')
    const more = buttons('More')[0]!
    expect(more.getAttribute('aria-expanded')).toBe('false')
    more.click()
    await flushPromises()
    expect(buttons('Less')[0]?.getAttribute('aria-expanded')).toBe('true')
    expect(note.classList).not.toContain('place-note--clipped')
    expect(card('Note')!.textContent).toContain('Paragraph 5 of the house.')
  })

  it('shows a long note that fits its column whole, with no fade and no More', async () => {
    // One paragraph of about 400 characters wraps into five lines in a wide desktop column.
    noteRenders(105, 105)
    record = sorochyntsi({ note: 'The mill stood by the pond until 1932. '.repeat(10).trim() })
    await visit()
    expect(card('Note')!.querySelector('p')!.classList).not.toContain('place-note--clipped')
    expect(buttons('More')).toEqual([])
  })

  it('shows a short note whole, with no More', async () => {
    await visit()
    expect(card('Note')!.textContent).toContain('Gogol was born here.')
    expect(buttons('More')).toEqual([])
  })

  it('shows the photos and scans taken at it or at a place inside it', async () => {
    await visit()
    const [asked] = sent('GET', '/media')
    const query = new URL(asked!.url).searchParams
    expect(query.get('place_id')).toBe(SOROCHYNTSI)
    expect(query.get('place_inside')).toBe('true')
    const gallery = card('Photos & scans')!
    expect(gallery.querySelector('.ik-card__header')?.textContent).toContain('2')
    const tiles = [...gallery.querySelectorAll('button')]
      .map((b) => b.getAttribute('aria-label'))
      .filter((label) => label?.startsWith('Open '))
    expect(tiles).toEqual([
      'Open The church square, 1910, 1 of 2',
      'Open Kovalenko house, front, 2 of 2',
    ])
    // The cover's title stays in the viewer, not under the picture.
    expect(gallery.textContent).not.toContain('The church square, 1910')
  })

  it('opens the viewer at the photo under "+N" when more than fit, and never Photos', async () => {
    photos = Array.from({ length: 7 }, (_, i) =>
      photo(`01a1566f-0000-7000-8000-0000000001d${i}`, `Photo ${i + 1}`, HOUSE),
    )
    await visit()
    const gallery = card('Photos & scans')!
    expect(gallery.querySelector('a[href^="/photos"]')).toBeNull()
    const more = [...gallery.querySelectorAll('button')].find((b) => b.textContent?.includes('+3'))!
    expect(more.getAttribute('aria-label')).toBe('Open +3 more: Photo 5, 5 of 7')
    more.click()
    await flushPromises()
    expect(wrapper!.findComponent(MediaViewer).props('index')).toBe(4)
  })

  describe('for an editor', () => {
    const original = globalThis.XMLHttpRequest
    afterEach(() => {
      globalThis.XMLHttpRequest = original
    })

    it('"+" uploads new photos with this place already set, then shows them', async () => {
      useAuthStore().applyUser({
        id: '01a1566f-0000-7000-8000-0000000000e0',
        username: 'editor',
        email: null,
        avatar_url: null,
        locale: 'en',
        is_admin: false,
        workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'editor' }],
        default_workspace_id: WORKSPACE,
      } as unknown as User)
      const forms: FormData[] = []
      const stored = photo('01a1566f-0000-7000-8000-0000000000d3', 'yard', SOROCHYNTSI)
      class FakeXhr {
        upload = { onprogress: null }
        onload: (() => void) | null = null
        onerror = null
        onabort = null
        status = 201
        responseText = JSON.stringify({ items: [stored] })
        open() {}
        setRequestHeader() {}
        send(form: FormData) {
          forms.push(form)
          queueMicrotask(() => this.onload?.())
        }
      }
      globalThis.XMLHttpRequest = FakeXhr as unknown as typeof XMLHttpRequest
      await visit()

      buttons('Add photos')[0]!.click()
      await flushPromises()
      const upload = wrapper!.findAllComponents(Modal).find((m) => m.props('title') === 'Upload')!
      expect(upload.props('show')).toBe(true)
      expect(upload.props('subtitle')).toBe('At Velyki Sorochyntsi')
      photos = [...photos, stored]
      wrapper!
        .findComponent(FileDropzone)
        .vm.$emit('update:modelValue', [new File(['jpeg'], 'yard.jpg')])
      await flushPromises()
      await flushPromises()

      expect(forms).toHaveLength(1)
      expect(forms[0]!.get('place_id')).toBe(SOROCHYNTSI)
      expect([...forms[0]!.keys()].sort()).toEqual(['file', 'kind', 'place_id'])
      // Closing the popup brings the new photo into the card.
      upload.vm.$emit('update:show', false)
      await flushPromises()
      expect(sent('GET', '/media')).toHaveLength(2)
      expect(card('Photos & scans')!.textContent).toContain('3')
    })
  })

  const choose = async (label: string) => {
    const option = [...document.body.querySelectorAll('[role="radio"]')].find(
      (item) => item.textContent?.trim() === label,
    ) as HTMLElement
    option.click()
    await flushPromises()
  }
  const datedRows = () =>
    [...document.body.querySelectorAll('.place-events--dated .place-event')].map((row) =>
      row.textContent!.replace(/\s+/g, ' ').trim(),
    )

  // A region's page once brought every event inside it, megabytes of them.
  describe('with more rows than the page brings', () => {
    const [group] = sorochyntsi().people_here
    const row = (n: number) => ({
      ...group!.events[0]!,
      id: `e-${n}`,
      label: `Event ${n}`,
      people: [{ id: `p-${n}`, display_name: `Person ${n}` }],
    })
    const next = (items: unknown[], cursor: string | null) =>
      Response.json({ items, next_cursor: cursor, has_more: cursor !== null })
    let replies: Record<string, (url: URL) => Response>

    beforeEach(() => {
      record = sorochyntsi({
        events: 4,
        events_here: [row(1), row(2)],
        events_cursor: 'c1',
        born_cursor: 'b1',
      })
      const reply = mocks.fetcher.getMockImplementation()!
      replies = {}
      mocks.fetcher.mockImplementation((input: unknown, init?: RequestInit) => {
        const url = new URL(String(input instanceof Request ? input.url : input), 'https://f.test')
        const own = replies[path(input)]
        return own ? Promise.resolve(own(url)) : reply(input, init)
      })
    })
    const labels = () => datedRows().map((text) => text.match(/Event \d/)![0])

    it('shows the next events after «Show more», and no button after the last', async () => {
      replies[`/places/${SOROCHYNTSI}/events`] = (url) =>
        url.searchParams.get('cursor') === 'c1' ? next([row(3)], 'c2') : next([row(4)], null)
      await visit()
      expect(labels()).toEqual(['Event 1', 'Event 2'])
      // Nothing more is read until it is asked for.
      expect(sent('GET', `/places/${SOROCHYNTSI}/events`)).toEqual([])
      const more = 'Show more: events here'
      buttons(more)[0]!.click()
      await flushPromises()
      expect(labels()).toEqual(['Event 1', 'Event 2', 'Event 3'])
      buttons(more)[0]!.click()
      await flushPromises()
      expect(labels()).toEqual(['Event 1', 'Event 2', 'Event 3', 'Event 4'])
      expect(buttons(more)).toEqual([])
    })

    it('keeps the rows and offers «Try again» when the next ones fail', async () => {
      let broken = true
      replies[`/places/${SOROCHYNTSI}/events`] = () =>
        broken ? new Response('{}', { status: 503 }) : next([row(3)], null)
      await visit()
      buttons('Show more: events here')[0]!.click()
      await flushPromises()
      expect(labels()).toEqual(['Event 1', 'Event 2'])
      broken = false
      buttons('Try again: events here')[0]!.click()
      await flushPromises()
      expect(labels()).toEqual(['Event 1', 'Event 2', 'Event 3'])
    })

    it('starts over from the server when the list has changed meanwhile', async () => {
      replies[`/places/${SOROCHYNTSI}/events`] = (url) =>
        url.searchParams.has('cursor')
          ? Response.json({ detail: { code: 'cursor_query_mismatch' } }, { status: 400 })
          : next([row(2), row(3)], null)
      await visit()
      buttons('Show more: events here')[0]!.click()
      await flushPromises()
      expect(labels()).toEqual(['Event 2', 'Event 3'])
    })

    it('shows more of those born here on its own', async () => {
      replies[`/places/${SOROCHYNTSI}/people`] = (url) => {
        expect(url.searchParams.get('part')).toBe('born')
        const person = { ...group!.person, id: 'p-late', display_name: 'Late Child' }
        return next([{ person, events: [] }], null)
      }
      await visit()
      buttons('Show more: born here')[0]!.click()
      await flushPromises()
      const names = [...document.body.querySelectorAll('.place-lived__people a')]
      expect(names.map((a) => a.textContent!.trim())).toEqual(['Mykola Kovalenko', 'Late Child'])
      expect(buttons('Show more: born here')).toEqual([])
    })
  })

  // Events here were not sorted: one list by date, like a village chronicle.
  it('lists the events here once each by date, a marriage with both partners', async () => {
    const [group] = record.people_here
    const birth = group!.events[0]!
    const event = (id: string, label: string, display: string | null, sort: number | null) => ({
      ...birth,
      id,
      type: 'custom' as const,
      label,
      date: display ? { ...birth.date!, display, sort_key: sort } : null,
      place: null,
      place_text: null,
    })
    const hanna = { id: 'p-hanna', display_name: 'Hanna Kovalenko' }
    const mykola = { id: MYKOLA_ID, display_name: 'Mykola Kovalenko' }
    record = sorochyntsi({
      events_here: [
        { ...event('e-birth', 'Birth', '14 May 1921', 1), people: [mykola] },
        { ...event('e-marriage', 'Marriage', '12 Oct 1947', 2), people: [mykola, hanna] },
        { ...event('e-baptism', 'Baptism', null, null), people: [hanna] },
      ],
    })
    await visit()
    expect(datedRows()).toEqual([
      expect.stringMatching(/^14 May 1921.*Birth · Mykola Kovalenko$/),
      expect.stringMatching(/^12 Oct 1947.*Marriage · Mykola Kovalenko & Hanna Kovalenko$/),
      expect.stringMatching(/^no date.*Baptism · Hanna Kovalenko$/),
    ])
    const marriage = [...document.body.querySelectorAll('.place-events--dated .place-event')][1]!
    expect([...marriage.querySelectorAll('a')].map((a) => a.getAttribute('href'))).toEqual([
      '/events/e-marriage',
      `/people/${MYKOLA_ID}`,
      '/people/p-hanna',
    ])
    // No by-person groups meanwhile.
    expect(document.body.querySelector('.place-person')).toBeNull()
  })

  it('remembers By person across a reload, and goes back to By date', async () => {
    await visit()
    await choose('By person')
    expect(datedRows()).toEqual([])
    wrapper!.unmount()
    wrapper = null
    document.body.innerHTML = ''
    await visit()
    expect(document.body.querySelector('.place-person')).not.toBeNull()
    await choose('By date')
    wrapper!.unmount()
    wrapper = null
    await visit()
    expect(datedRows()).toHaveLength(1)
  })

  it('groups the events here by person with the place then and now', async () => {
    await visit()
    await choose('By person')
    const mykola = [...document.body.querySelectorAll('section')].find((section) =>
      section.querySelector('h2')?.textContent?.includes('Mykola Kovalenko'),
    )!
    expect(mykola.querySelector('a')?.getAttribute('href')).toBe(`/people/${MYKOLA_ID}`)
    expect(mykola.textContent).toContain('14 May 1921')
    expect(mykola.textContent).toContain('Velyki Sorochyntsi, Myrhorod raion, Poltava gubernia')
    expect(mykola.textContent).toContain('now: … Poltava oblast')
    expect(document.body.textContent).toContain('Born here')
  })

  it("links each event here to the event's page", async () => {
    await visit()
    const birth = [...document.body.querySelectorAll('.place-event a')].find(
      (link) => link.textContent?.trim() === 'Birth',
    )
    expect(birth?.getAttribute('href')).toBe('/events/01a1566f-0000-7000-8000-0000000000e1')
  })

  // The header card's buttons: the icon-only ones carry no text, only their name.
  const headerButtons = () =>
    [...document.body.querySelectorAll('.place-head button')]
      .filter((b) => !b.closest('[popover], dialog'))
      .map((b) => ({
        name: b.getAttribute('aria-label'),
        text: b.textContent?.trim(),
      }))

  it('puts Edit, Merge and Delete at the top of the header as named icon buttons on a desktop', async () => {
    record = unused()
    await visit()
    expect(headerButtons()).toEqual([
      { name: 'Edit', text: '' },
      { name: 'Merge into another place', text: '' },
      { name: 'Delete', text: '' },
    ])
    buttons('Merge into another place')[0]!.click()
    await flushPromises()
    expect(modal('Merge').props('show')).toBe(true)
  })

  // A tap on a phone left the tooltip standing over the page.
  describe('Delete in the header', () => {
    afterEach(() => vi.unstubAllGlobals())

    it('is off while an import runs', async () => {
      record = unused()
      await visit()
      await whileAnImportRuns(() => {
        expect(buttons('Delete')[0]!.disabled).toBe(true)
      })
    })

    it('is named in a tooltip to a mouse, keeps its danger colour and opens the dialog', async () => {
      device({ hover: true })
      record = unused()
      await visit()
      const remove = buttons('Delete')[0]!
      expect(remove.getAttribute('title')).toBe('Delete')
      expect(remove.classList.contains('ik-button--danger')).toBe(true)
      remove.click()
      await flushPromises()
      expect(modal('Delete').props('show')).toBe(true)
    })
  })

  it('gathers the actions into "..." on a phone, where each still opens its dialog', async () => {
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    happy.setViewport({ width: 390, height: 844 })
    try {
      record = unused()
      await visit()
      expect(headerButtons()).toEqual([{ name: 'Place actions', text: '' }])
      const menu = () => buttons('Place actions')[0]!

      menu().click()
      await flushPromises()
      buttons('Merge into another place')[0]!.click()
      await flushPromises()
      expect(modal('Merge').props('show')).toBe(true)
      buttons('Cancel').at(-1)!.click()
      await flushPromises()

      menu().click()
      await flushPromises()
      buttons('Delete')[0]!.click()
      await flushPromises()
      expect(modal('Delete').props('show')).toBe(true)
      expect(modalText()).toContain('Velyki Sorochyntsi goes with its 2 names and 2 jurisdictions.')
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  it('offers delete only when nothing uses the place', async () => {
    await visit()
    expect(
      buttons('Delete').filter((b) => !b.closest('dialog:not([open]), [popover]')),
    ).toHaveLength(0)
  })

  it('deletes an unused place and goes to the list', async () => {
    record = unused()
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    expect(modalText()).toContain('Velyki Sorochyntsi goes with its 2 names and 2 jurisdictions.')

    buttons('Delete').at(-1)!.click()
    await flushPromises()
    expect(sent('DELETE', `/places/${SOROCHYNTSI}`)).toHaveLength(1)
    expect(router.currentRoute.value.path).toBe('/places')
  })

  it('names what uses it when the server refuses the delete, and offers the merge', async () => {
    record = unused()
    deleteReply = () =>
      Response.json(
        {
          detail: {
            code: 'place.in_use',
            message: 'Events, sources or other places use this place',
            params: { events: '2', sources: '1', children: '0' },
          },
        },
        { status: 409 },
      )
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    buttons('Delete').at(-1)!.click()
    await flushPromises()

    expect(modal('Delete').props('show')).toBe(true)
    expect(modalText()).toContain(
      'Velyki Sorochyntsi is in use: 2 events and 1 source. Merge it into another place instead.',
    )
    expect(router.currentRoute.value.path).toBe(`/places/${SOROCHYNTSI}`)
    buttons('Merge into another place').at(-1)!.click()
    await flushPromises()
    expect(modal('Delete').props('show')).toBe(false)
    expect(modal('Merge').props('show')).toBe(true)
  })

  /** Open the merge dialog and pick Poltava as the place that stays. */
  async function mergeIntoPoltava() {
    await visit()
    buttons('Merge into another place')[0]!.click()
    await flushPromises()
    document.body
      .querySelector<HTMLElement>(
        'dialog[open] [aria-label="Poltava, Poltava oblast, Settlement"]',
      )!
      .click()
    await flushPromises()
  }

  it('merges into a picked place (never itself), naming what moves, once', async () => {
    let answer: (response: Response) => void = () => {}
    mergeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await visit()
    buttons('Merge into another place')[0]!.click()
    await flushPromises()

    const offered = [
      ...document.body.querySelectorAll('dialog[open] [aria-label$=", Settlement"]'),
    ].map((item) => item.getAttribute('aria-label'))
    expect(offered).toContain('Poltava, Poltava oblast, Settlement')
    expect(offered.some((label) => label?.startsWith('Velyki Sorochyntsi'))).toBe(false)

    document.body
      .querySelector<HTMLElement>(
        'dialog[open] [aria-label="Poltava, Poltava oblast, Settlement"]',
      )!
      .click()
    await flushPromises()
    expect(modalText()).toContain(
      '2 names, 1 place inside, 4 events, 1 source and 3 photos and scans move to Poltava',
    )
    expect(modalText()).toContain('The note is added after the note of Poltava')
    expect(modalText()).toContain('2 names, jurisdictions or places inside both have: kept once')
    expect(modalText()).toContain('This place is deleted; links to it open the one that stays.')

    buttons('Merge').at(-1)!.click()
    buttons('Merge').at(-1)!.click()
    await flushPromises()
    expect(buttons('Cancel').at(-1)!.disabled).toBe(true)
    answer(Response.json(merged()))
    await flushPromises()

    const merges = sent('POST', `/places/${SOROCHYNTSI}/merge`)
    expect(merges).toHaveLength(1)
    expect(await merges[0]!.json()).toEqual({ into: POLTAVA })
    expect(router.currentRoute.value.path).toBe(`/places/${POLTAVA}`)
  })

  it('says before the merge which coordinates and which type are dropped', async () => {
    record = sorochyntsi({ type: 'building', latitude: 50.02134, longitude: 33.94 })
    previewReply = () =>
      Response.json(
        merged({ coordinates_result: 'conflict', latitude: 50.02111, longitude: 33.94 }),
      )
    await mergeIntoPoltava()
    // Less than the header's two decimals apart: written so the two can be told apart.
    expect(modalText()).toContain(
      'Poltava keeps 50.02111, 33.94; 50.02134, 33.94 of this place are dropped.',
    )
    expect(modalText()).toContain('Poltava keeps its type: Settlement, not Building.')
  })

  it('says what passes to a place that lacks it, and a name that changes', async () => {
    previewReply = () =>
      Response.json(
        merged({
          note_result: 'taken',
          coordinates_result: 'taken',
          name: 'Полтава',
          kept_once: 0,
        }),
      )
    await mergeIntoPoltava()
    for (const line of [
      'The note moves to Poltava',
      'Poltava takes the coordinates',
      'Its name today becomes Полтава',
    ])
      expect(modalText()).toContain(line)
    expect(modalText()).not.toContain('kept once')
    expect(modalText()).not.toContain('dropped')
  })

  it('shows a refused merge on the picked place, before Merge can be pressed', async () => {
    previewReply = () =>
      Response.json(
        {
          detail: {
            code: 'place.cycle',
            message: 'A place cannot lie inside itself',
            params: { path: 'into' },
          },
        },
        { status: 422 },
      )
    await mergeIntoPoltava()
    const field = [...document.body.querySelectorAll('dialog[open] fieldset')].find((item) =>
      item.textContent?.includes('The place that stays'),
    )
    expect(field?.textContent).toContain('A place cannot lie inside itself')
    expect(buttons('Merge').at(-1)!.disabled).toBe(true)
    expect(sent('POST', `/places/${SOROCHYNTSI}/merge`)).toHaveLength(0)
    expect(router.currentRoute.value.path).toBe(`/places/${SOROCHYNTSI}`)
  })

  it("opens the place that stays on a merged place's old link", async () => {
    record = poltava()
    await visit()
    expect(router.currentRoute.value.path).toBe(`/places/${POLTAVA}`)
    expect(document.querySelector('h1')?.textContent).toBe('Poltava')
  })

  describe('its layout', () => {
    afterEach(() => {
      vi.unstubAllGlobals()
    })
    const column = (title: string) => card(title)?.parentElement
    const LEFT = ['Note', 'Events here', 'Places inside']
    const RIGHT = [
      'Photos & scans',
      'Names over time',
      'Lies in',
      'Born, married, died here',
      'Sources made here',
    ]

    it('is two columns on a desktop: the long reading left, photos and short facts right', async () => {
      await visit()
      const left = column('Note')!
      const right = column('Photos & scans')!
      expect(right).not.toBe(left)
      expect(right.parentElement).toBe(left.parentElement)
      const titles = (stack: Element) =>
        [...stack.children].map(
          (child) =>
            child.querySelector('.ik-card__title, .inator-section-header__title')?.textContent,
        )
      expect(titles(left)).toEqual(LEFT)
      expect(titles(right)).toEqual(RIGHT)
    })

    // A window this wide, resizable while the page is open (a rotated tablet, a dragged edge).
    function viewport(width: number) {
      const listeners = new Set<[string, (event: { matches: boolean }) => void]>()
      const state = { width }
      const matches = (query: string) => {
        const max = /max-width:\s*(\d+)px/.exec(query)
        return max ? state.width <= Number(max[1]) : false
      }
      vi.stubGlobal('matchMedia', (query: string) => ({
        get matches() {
          return matches(query)
        },
        media: query,
        addEventListener: (_: string, listener: (event: { matches: boolean }) => void) =>
          listeners.add([query, listener]),
        removeEventListener() {},
        addListener: (listener: (event: { matches: boolean }) => void) =>
          listeners.add([query, listener]),
        removeListener() {},
      }))
      return async (next: number) => {
        state.width = next
        for (const [query, listener] of listeners) listener({ matches: matches(query) })
        await flushPromises()
      }
    }
    // What the page's grid lays out: a column that gives way passes its cards on.
    const laidOut = (grid: Element): HTMLElement[] =>
      [...grid.children].flatMap((child) =>
        (child as HTMLElement).style.display === 'contents'
          ? laidOut(child)
          : [child as HTMLElement],
      )

    // 390: a phone; 820: a tablet upright, where the grid is one column too (below 900 px).
    it.each([390, 820])(
      'is one column at %i px: the note, the photos and short facts, then the lists',
      async (width) => {
        viewport(width)
        await visit()
        const grid = column('Note')!.parentElement!
        const cards = laidOut(grid)
        expect(cards).toContain(card('Photos & scans'))
        const titles = cards
          .sort((a, b) => Number(a.style.order) - Number(b.style.order))
          .map(
            (element) =>
              element.querySelector('.ik-card__title, .inator-section-header__title')?.textContent,
          )
        expect(titles).toEqual([
          'Note',
          'Photos & scans',
          'Names over time',
          'Lies in',
          'Events here',
          'Places inside',
          'Born, married, died here',
          'Sources made here',
        ])
      },
    )

    it('keeps an open photo viewer open when the page turns into one column and back', async () => {
      const resize = viewport(1280)
      await visit()
      card('Photos & scans')!
        .querySelector<HTMLButtonElement>('button[aria-label^="Open "]')!
        .click()
      await flushPromises()
      expect(wrapper!.findComponent(MediaViewer).props('index')).toBe(0)
      const asked = sent('GET', '/media').length

      await resize(390)
      expect(wrapper!.findComponent(MediaViewer).props('index')).toBe(0)
      await resize(1280)
      expect(wrapper!.findComponent(MediaViewer).props('index')).toBe(0)
      expect(sent('GET', '/media')).toHaveLength(asked)
    })
  })
})
