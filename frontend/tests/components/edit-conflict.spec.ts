// Two people edit one record. The server below keeps the record and its version, as the real
// one does: a save from a form opened before someone else's save is refused with who and when,
// what was typed stays, and loading the newer version lists it to put back or copy.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Component } from 'vue'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse, type User } from '../../src/api/client'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import EventDrawer from '../../src/components/EventDrawer.vue'
import FamilyEditorDrawer from '../../src/components/FamilyEditorDrawer.vue'
import MediaEditDrawer from '../../src/components/MediaEditDrawer.vue'
import NameFormsCard from '../../src/components/NameFormsCard.vue'
import PlaceDrawer from '../../src/components/PlaceDrawer.vue'
import SourceDrawer from '../../src/components/SourceDrawer.vue'
import { useAuthStore } from '../../src/stores/auth'
import { citationOut, S1, S4 } from '../support/citations'
import { sorochyntsi } from '../support/placesUi'
import { path, repositories, requests, sourceS1 } from '../support/sources'

const V1 = '2026-12-22T10:00:00.123456Z'
const V2 = '2026-12-22T11:30:00.654321Z'

type Server = { route: string; record: Record<string, unknown>; you?: boolean; by?: string | null }
let server: Server

/** Someone else saves: the record has these fields now, and a new version. */
function savedMeanwhile(fields: Record<string, unknown>) {
  server.record = { ...server.record, ...fields, version: V2 }
}

function answer(request: Request, body: Record<string, unknown> | null): Response {
  const route = path(request.url)
  if (route === '/repositories') return Response.json({ items: repositories })
  if (route === '/name-forms') return Response.json({ patronymics: [server.record], surnames: [] })
  if (route !== server.route) return Response.json({ items: [] })
  if (request.method === 'GET') return Response.json(server.record)
  if (body?.seen_version !== server.record.version) {
    const params = {
      changed_at: server.record.version,
      changed_by: server.by === undefined ? 'bob' : server.by,
      changed_by_you: server.you ?? false,
    }
    return Response.json(
      { detail: { code: 'record_changed', message: '', params } },
      { status: 409 },
    )
  }
  return Response.json(server.record)
}

async function saves(): Promise<Record<string, unknown>[]> {
  const sent = requests(mocks.fetcher.mock.calls).filter((item) => item.method === 'PATCH')
  return Promise.all(sent.map((request) => request.json()))
}

function button(label: string, root: ParentNode = document.body): HTMLButtonElement {
  // A closed dialog's buttons are in the page too.
  const found = [...root.querySelectorAll('button')].find(
    (b) =>
      b.closest('dialog')?.open !== false &&
      (b.textContent?.trim() === label || b.getAttribute('aria-label') === label),
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}
/** Each form's Save says what it saves («Save», «Save source», «Save place»). */
async function save() {
  const [found] = [...document.body.querySelectorAll('dialog[open]')]
    .reverse()
    .map((dialog) =>
      [...dialog.querySelectorAll('button')]
        .filter((item) => item.closest('dialog') === dialog)
        .find((item) => /^Save( \w+)?$/.test(item.textContent?.trim() ?? '')),
    )
    .filter(Boolean)
  found!.click()
  await flushPromises()
}
async function press(label: string) {
  button(label).click()
  await flushPromises()
}

/** An input or text area by its accessible name, its field's label or its placeholder. */
function field(label: string, nth = 0): HTMLInputElement {
  const controls = [...document.body.querySelectorAll<HTMLInputElement>('input, textarea')]
  const found = controls.filter(
    (item) =>
      item.getAttribute('aria-label') === label ||
      item.placeholder === label ||
      item.closest('label')?.textContent?.trim().startsWith(label),
  )
  if (!found[nth]) throw new Error(`no ${label} field`)
  return found[nth]!
}
async function type(label: string, value: string, nth = 0) {
  const input = field(label, nth)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

const dialogText = () => document.body.querySelector('dialog[open]')?.textContent ?? ''
/** What the user typed, as the form lists it: «label: text». */
const typed = () =>
  [...document.body.querySelectorAll('section[aria-label="What you typed"] li')].map((item) =>
    [...item.querySelectorAll('span, p')]
      .slice(0, 2)
      .map((part) => part.textContent?.trim())
      .join(': '),
  )

/** «Discard changes?» is on the screen. */
const asked = () =>
  [...document.body.querySelectorAll('dialog[open]')]
    .at(-1)!
    .textContent!.startsWith('Discard changes?')

let wrapper: ReturnType<typeof mount> | null = null

async function open(form: Component, props: Record<string, unknown>) {
  wrapper = mount(form, { attachTo: document.body, props: { show: false, ...props } })
  await wrapper.setProps({ show: true })
  await flushPromises()
}

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const [request] = requests([[input, init]])
    return answer(request!, typeof init?.body === 'string' ? JSON.parse(init.body) : null)
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

// -- a person -----------------------------------------------------------------------

const name = (id: string, given: string, surname: string, position = 0, type = 'birth') => ({
  id,
  position,
  type,
  given,
  call_name: null,
  patronymic: null,
  surname,
  prefix: null,
  suffix: null,
  nickname: null,
  note: null,
  script: 'latin',
  display: `${given} ${surname}`,
  citations: [] as unknown[],
})
const olena = () => ({
  id: 'olena',
  version: V1,
  display_name: 'Olena Kovalenko',
  sex: 'female',
  living_override: null,
  living_derived: null,
  biography: 'A teacher in Lubny.',
  names: [name('birth', 'Olena', 'Kovalenko')],
})

describe('a person someone else saved first', () => {
  beforeEach(async () => {
    server = { route: '/people/olena', record: olena() }
    await open(EditPersonDrawer, { person: olena() })
  })

  it('refuses the save, says who, and keeps everything typed', async () => {
    await type('e.g. Hanna', 'Olena Mariia')
    savedMeanwhile({ names: [...olena().names, name('married', 'Olena', 'Shevchenko', 1)] })
    await save()

    expect(await saves()).toMatchObject([{ seen_version: V1 }])
    expect(dialogText()).toContain('Changed by bob')
    expect(dialogText()).toContain('Nothing is saved yet')
    expect(field('e.g. Hanna').value).toBe('Olena Mariia')
    expect(wrapper!.emitted('saved')).toBeUndefined()
    expect(wrapper!.emitted('update:show')).toBeUndefined()
  })

  it('loads the newer version on request and lists what was typed; nothing merges by itself', async () => {
    await type('e.g. Hanna', 'Olena Mariia')
    await type('Biography', 'She taught until 1954.')
    savedMeanwhile({
      names: [...olena().names, name('married', 'Olena', 'Shevchenko', 1, 'married')],
      biography: 'A teacher in Lubny and Kyiv.',
    })
    await save()
    const native = Element.prototype.scrollIntoView
    const scrolled = vi.fn()
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled(this.getAttribute('aria-label'))
    }
    await press('Load the newer version')

    // The page behind shows it too: it stays when the form is closed without saving.
    expect(wrapper!.emitted('newer')).toEqual([[server.record]])
    // The reader starts at what became of their text.
    expect(document.activeElement?.getAttribute('aria-label')).toBe('What you typed')
    Element.prototype.scrollIntoView = native
    expect(scrolled).toHaveBeenCalledWith('What you typed')
    // The form is bob's version, whole.
    expect(field('e.g. Hanna').value).toBe('Olena')
    expect(field('e.g. Shevchuk', 1).value).toBe('Shevchenko')
    expect(field('Biography').value).toBe('A teacher in Lubny and Kyiv.')
    expect(typed()).toEqual(['Given names: Olena Mariia', 'Biography: She taught until 1954.'])

    // One comes back, the other stays as bob wrote it.
    await press('Put back: Given names')
    expect(field('e.g. Hanna').value).toBe('Olena Mariia')
    await save()
    const last = (await saves()).at(-1)!
    expect(last.seen_version).toBe(V2)
    expect(last).not.toHaveProperty('biography')
    expect(
      (last.names as { given: string; surname: string }[]).map((n) => [n.given, n.surname]),
    ).toEqual([
      ['Olena Mariia', 'Kovalenko'],
      ['Olena', 'Shevchenko'],
    ])
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it('takes a text that was put back out again', async () => {
    await type('Biography', 'She taught until 1954.')
    savedMeanwhile({ biography: 'A teacher in Lubny and Kyiv.' })
    await save()
    await press('Load the newer version')
    await press('Put back: Biography')
    expect(field('Biography').value).toBe('She taught until 1954.')
    await press('Undo: Biography')
    expect(field('Biography').value).toBe('A teacher in Lubny and Kyiv.')
  })

  it('asks before closing while typed text is only in the list', async () => {
    await type('Biography', 'She taught until 1954.')
    savedMeanwhile({ biography: 'A teacher in Lubny and Kyiv.' })
    await save()
    await press('Load the newer version')
    await press('Cancel')
    expect(document.body.textContent).toContain('Discard changes?')
    expect(wrapper!.emitted('update:show')).toBeUndefined()
  })

  it('brings back a new name, a removed one and a name deleted meanwhile', async () => {
    wrapper!.unmount()
    const two = [...olena().names, name('nick', 'Lesia', 'Kovalenko', 1, 'also_known_as')]
    server.record = { ...olena(), names: two }
    await open(EditPersonDrawer, { person: { ...olena(), names: two } })
    await press('Add name')
    await type('e.g. Hanna', 'Olha', 2)
    await type('e.g. Hanna', 'Olena Mariia', 0)
    await press('Remove name 2')
    // Bob deleted the very name whose spelling was corrected here.
    savedMeanwhile({ names: [two[1]] })
    await save()
    await press('Load the newer version')
    expect(typed()).toEqual([
      'Given names of Olena Kovalenko: Olena Mariia',
      'Lesia Kovalenko: Removed',
      'New name: Olha',
    ])
    await press('Put back: Given names of Olena Kovalenko')
    await press('Put back: New name')
    await press('Put back: Lesia Kovalenko')
    await save()
    const names = (await saves()).at(-1)!.names as { id?: string; given: string; surname: string }[]
    expect(names.map((n) => [n.id ?? null, n.given, n.surname])).toEqual([
      [null, 'Olena Mariia', 'Kovalenko'],
      [null, 'Olha', null],
    ])
  })

  it('keeps the sources somebody else added when the user’s own are put back', async () => {
    wrapper!.unmount()
    const first = citationOut('c1', S1, { page: 'f. 12' })
    const cited = (citations: unknown[]) => ({ names: [{ ...olena().names[0]!, citations }] })
    server.record = { ...olena(), ...cited([first]) }
    await open(EditPersonDrawer, { person: { ...olena(), ...cited([first]) } })
    await press('Sources for this name · 1')
    await press(`Remove the citation of S1 ${S1.title}`)
    savedMeanwhile(cited([first, citationOut('c2', S4)]))
    await save()
    await press('Load the newer version')
    expect(typed()[0]).toContain('Sources: Removed: S1')
    await press('Put back: Sources')
    await save()
    const names = (await saves()).at(-1)!.names as { citations: { id: string }[] }[]
    expect(names[0]!.citations.map((item) => item.id)).toEqual(['c2'])
  })

  it('puts back an edited source as edited, and one deleted meanwhile as a new one', async () => {
    wrapper!.unmount()
    const [kept, gone] = [citationOut('c1', S1, { page: 'f. 12' }), citationOut('c2', S4)]
    const cited = (citations: unknown[]) => ({ names: [{ ...olena().names[0]!, citations }] })
    server.record = { ...olena(), ...cited([kept, gone]) }
    await open(EditPersonDrawer, { person: { ...olena(), ...cited([kept, gone]) } })
    await press('Sources for this name · 2')
    for (const [source, page] of [
      [S1, 'f. 12v'],
      [S4, 'p. 3'],
    ] as const) {
      await press(`Edit the citation of ${source.label} ${source.title}`)
      await type('Page', page)
      await press(`Close the citation of ${source.label} ${source.title}`)
    }
    // Bob noted something on the first and deleted the second.
    savedMeanwhile(cited([{ ...kept, note: 'Hard to read.' }]))
    await save()
    await press('Load the newer version')
    await press('Put back: Sources')
    await save()
    const names = (await saves()).at(-1)!.names as { citations: Record<string, unknown>[] }[]
    expect(names[0]!.citations.map((item) => [item.id ?? null, item.source_id, item.page])).toEqual(
      [
        ['c1', S1.id, 'f. 12v'],
        [null, S4.id, 'p. 3'],
      ],
    )
  })

  it('words a change of one’s own, and a change by an account that is gone', async () => {
    await type('Biography', 'x')
    server.you = true
    savedMeanwhile({ biography: 'y' })
    await save()
    expect(dialogText()).toContain('You changed this in another tab or on another device')
    server.you = false
    server.by = null
    await save()
    expect(dialogText()).toContain('Changed by someone else')
  })

  it('says so when the record is gone, and keeps the form as it is', async () => {
    await type('Biography', 'She taught until 1954.')
    savedMeanwhile({})
    await save()
    server.route = '/people/nobody'
    mocks.fetcher.mockImplementation(async () =>
      Response.json(
        { detail: { code: 'person.not_found', message: 'Person not found' } },
        { status: 404 },
      ),
    )
    await press('Load the newer version')
    expect(dialogText()).toContain('no longer in the archive')
    expect(field('Biography').value).toBe('She taught until 1954.')
  })
})

// -- the other forms ------------------------------------------------------------------

const wedding = {
  id: 'wedding',
  version: V1,
  title: 'Wedding',
  kind: 'photo',
  content_type: 'image/jpeg',
  thumbnail_url: '/t',
  date: null,
  place: null,
  description: 'On the porch.',
}
const rule = {
  id: 'p1',
  version: V1,
  updated_at: V1,
  kind: 'exact',
  name: 'Оверко',
  son: 'Оверкович',
  daughter: 'Оверківна',
}

/** One case per form: what the user types, what bob saves, what the list says. */
const forms: {
  what: string
  route: string
  record: Record<string, unknown>
  show: () => Promise<void>
  type: [string, string]
  meanwhile: Record<string, unknown>
  after: string
  listed: string
  put: string
  sent: Record<string, unknown>
  /** It sits on a page that shows the record (the name rules load their own list). */
  page: boolean
}[] = [
  {
    what: 'a place',
    route: `/places/${sorochyntsi().id}`,
    record: { ...sorochyntsi(), version: V1 },
    show: () => open(PlaceDrawer, { place: { ...sorochyntsi(), version: V1 } }),
    type: ['Place note', 'The fair since 1720.'],
    meanwhile: { note: 'Gogol was born here in 1809.' },
    after: 'Gogol was born here in 1809.',
    listed: 'Note: The fair since 1720.',
    put: 'Note',
    sent: { note: 'The fair since 1720.' },
    page: true,
  },
  {
    what: 'a source',
    route: `/sources/${sourceS1().id}`,
    record: { ...sourceS1(), version: V1 },
    show: () => open(SourceDrawer, { source: { ...sourceS1(), version: V1 } }),
    type: ['Source title', 'Metric book of 1921'],
    meanwhile: { title: 'Metric book, 1921–1923' },
    after: 'Metric book, 1921–1923',
    listed: 'Title: Metric book of 1921',
    put: 'Title',
    sent: { title: 'Metric book of 1921' },
    page: true,
  },
  {
    what: 'a photo',
    route: '/media/wedding',
    record: wedding,
    show: () => open(MediaEditDrawer, { media: wedding }),
    type: ['Description', 'Hanna and Petro.'],
    meanwhile: { description: 'On the porch in Lubny.' },
    after: 'On the porch in Lubny.',
    listed: 'Description: Hanna and Petro.',
    put: 'Description',
    sent: { description: 'Hanna and Petro.' },
    page: true,
  },
  {
    what: 'a name rule',
    route: '/name-forms/patronymics/p1',
    record: rule,
    show: async () => {
      useAuthStore().applyUser({
        id: 'u',
        username: 'alice',
        workspaces: [{ id: 'w', kind: 'personal', name: 'Personal', role: 'owner' }],
        default_workspace_id: 'w',
      } as unknown as User)
      await open(NameFormsCard, {})
      document.body.querySelector<HTMLButtonElement>('.fam-names__open button')!.click()
      await flushPromises()
      document.body.querySelector<HTMLElement>('.fam-names__rows .fam-row-title')!.click()
      await flushPromises()
    },
    type: ['Son’s form', 'Оверкійович'],
    meanwhile: { son: 'Оверків' },
    after: 'Оверків',
    listed: 'Son’s form: Оверкійович',
    put: 'Son’s form',
    sent: { son: 'Оверкійович' },
    page: false,
  },
]

describe.each(forms)('$what someone else saved first', (form) => {
  it('refuses, loads the newer version on request, and puts back what was typed', async () => {
    server = { route: form.route, record: form.record }
    await form.show()
    const [label, text] = form.type
    await type(label, text)
    savedMeanwhile(form.meanwhile)
    await save()
    // Only what the user changed goes out, with the version the form was opened with.
    expect(await saves()).toEqual([{ ...form.sent, seen_version: V1 }])
    expect(document.body.textContent).toContain('Changed by bob')
    expect(field(label).value).toBe(text)

    await press('Load the newer version')
    expect(field(label).value).toBe(form.after)
    expect(typed()).toEqual([form.listed])

    // The typed text is only in that list now: closing asks first.
    await press('Cancel')
    expect(asked()).toBe(true)
    await press('Keep editing')
    // The page around takes the version the form shows.
    if (form.page) expect(wrapper!.emitted('newer')).toEqual([[server.record]])

    const again = button(`Put back: ${form.put}`)
    again.focus()
    again.click()
    await flushPromises()
    expect(document.activeElement).toBe(again)
    expect(field(label).value).toBe(text)
    await save()
    expect((await saves()).at(-1)).toEqual({ ...form.sent, seen_version: V2 })
  })
})

it('a place’s names: the one somebody added stays when the user’s change is put back', async () => {
  const before = { ...sorochyntsi(), version: V1 }
  server = { route: `/places/${before.id}`, record: before }
  await open(PlaceDrawer, { place: before })
  await type('Name 2', 'Velyki Sorochintsi')
  const [first, second] = before.names
  savedMeanwhile({
    names: [
      first,
      second,
      { name: 'Sorochynets', lang: 'uk', position: 2, valid: null, current: true },
    ],
  })
  await save()
  await press('Load the newer version')
  expect(typed()).toEqual(['Name: Velyki Sorochintsi · uk · from 1919'])
  await press('Put back: Name')
  await save()
  const names = (await saves()).at(-1)!.names as { name: string }[]
  expect(names.map((item) => item.name)).toEqual([
    'Sorochintsy',
    'Velyki Sorochintsi',
    'Sorochynets',
  ])
})

// -- a repository, edited from inside the source form -----------------------------------

describe('a repository in the source form', () => {
  const [, dapo] = repositories
  const source = { ...sourceS1(), version: V1 }
  let kept: Record<string, unknown>[]

  beforeEach(async () => {
    server = { route: `/sources/${source.id}`, record: source }
    kept = repositories.map((item) => ({ ...item, version: V1 }))
    const answers = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const [request] = requests([[input, init]])
      const route = path(request!.url)
      if (route === '/repositories') return Response.json({ items: kept })
      if (!route.startsWith('/repositories/')) return answers(input, init)
      const own = kept.find((item) => route.endsWith(String(item.id)))!
      if (request!.method === 'DELETE') {
        kept = kept.filter((item) => item !== own)
        // The server takes it off its sources, which are then of a newer version.
        savedMeanwhile({ repository: null })
        return Response.json({ ok: true, sources_detached: 1 })
      }
      server.record = { ...server.record, version: own.version }
      return answer(new Request(`https://x.test/api${server.route}`, { method: 'PATCH' }), {
        ...JSON.parse(String(init!.body)),
      })
    })
    await open(SourceDrawer, { source })
    await press('Edit repository')
  })

  it('refuses a correction made on an older version and lists what was typed', async () => {
    await type('Note on the repository', 'Closed on Mondays.')
    kept = kept.map((item) =>
      item.id === dapo!.id ? { ...item, note: 'Moved in 2025.', version: V2 } : item,
    )
    await save()
    expect(document.body.textContent).toContain('Changed by bob')
    await press('Load the newer version')
    expect(field('Note on the repository').value).toBe('Moved in 2025.')
    expect(typed()).toEqual(['Note: Closed on Mondays.'])
    await press('Cancel')
    expect(asked()).toBe(true)
    // Closed without saving, the picker holds the newer record: opened again it is there.
    await press('Discard')
    await press('Edit repository')
    expect(field('Note on the repository').value).toBe('Moved in 2025.')
    expect(typed()).toEqual([])
  })

  it('does not take the user’s own deletion for somebody else’s change of the source', async () => {
    await press('Delete')
    await press('Delete repository')
    await type('Source title', 'Metric book of 1921')
    await save()
    expect((await saves()).at(-1)).toEqual({ title: 'Metric book of 1921', seen_version: V2 })
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })
})

// -- an event ----------------------------------------------------------------------------

const taking = (id: string, display_name: string, role: string, position: number) => ({
  person_id: id,
  family_id: null,
  role,
  position,
  display_name,
  preferred: true,
  portrait_url: null,
})
const year = (value: number) => ({
  qualifier: 'exact',
  calendar: 'gregorian',
  start: { year: value, month: null, day: null },
  end: null,
  phrase: null,
  display: String(value),
})
const baptism = {
  id: 'baptism',
  version: V1,
  type: 'baptism',
  custom_type: null,
  label: 'Baptism',
  date: year(1921),
  place: null,
  place_text: null,
  description: null,
  note: null,
  media: [],
  citations: [],
  participants: [taking('olena', 'Olena Kovalenko', 'principal', 0)],
  role: 'principal',
  preferred: true,
  family: null,
}
const withEvents = (event: Record<string, unknown>) => ({
  ...olena(),
  events: [event],
  relatives: { parents: [], siblings: [], step_parents: [], families: [] },
})

describe('an event someone else saved first', () => {
  type Sheet = { open: (request: { eventId: string }) => void }

  /** The page's person holds the event; the save goes to the event itself. */
  async function openEvent(person = withEvents(baptism)) {
    const answers = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const [request] = requests([[input, init]])
      if (path(request!.url) === '/people/olena') return Response.json(withEvents(server.record))
      return answers(input, init)
    })
    wrapper = mount(EventDrawer, { attachTo: document.body, props: { person } as never })
    ;(wrapper.vm as unknown as Sheet).open({ eventId: 'baptism' })
    await flushPromises()
  }
  const year1 = () => field('14 May 1921, 07.07.2012, c. 1921, 1921')

  beforeEach(() => {
    server = { route: '/events/baptism', record: baptism }
  })

  it('sends only what was changed, so nothing else can be overwritten', async () => {
    await openEvent()
    await type('Note', 'From the metric book.')
    await save()
    expect(await saves()).toEqual([{ note: 'From the metric book.', seen_version: V1 }])
  })

  it('keeps the godparent and the note added meanwhile, and the typed date', async () => {
    await openEvent()
    expect(year1().value).toBe('1921')
    await type('14 May 1921, 07.07.2012, c. 1921, 1921', '1922')
    savedMeanwhile({
      note: 'The godfather was the miller.',
      participants: [...baptism.participants, taking('ivan', 'Ivan Bondar', 'godparent', 1)],
    })
    await save()
    expect(dialogText()).toContain('Changed by bob')
    expect(year1().value).toBe('1922')

    await press('Load the newer version')
    expect(year1().value).toBe('1921')
    expect(dialogText()).toContain('Ivan Bondar')
    expect(typed()).toEqual(['Date: 1922'])
    await press('Cancel')
    expect(asked()).toBe(true)
    await press('Keep editing')
    await press('Put back: Date')
    expect(year1().value).toBe('1922')
    await save()
    expect((await saves()).at(-1)).toEqual({ date: { text: '1922' }, seen_version: V2 })
  })

  it('puts back the user’s own change of the people beside the one made meanwhile', async () => {
    const midwife = taking('hanna', 'Hanna Marchenko', 'witness', 1)
    const before = { ...baptism, participants: [...baptism.participants, midwife] }
    server.record = before
    await openEvent(withEvents(before))
    await press('Remove Hanna Marchenko')
    savedMeanwhile({
      participants: [...before.participants, taking('ivan', 'Ivan Bondar', 'godparent', 2)],
    })
    await save()
    await press('Load the newer version')
    expect(typed()).toEqual(['Others: Removed: Hanna Marchenko (witness)'])
    await press('Put back: Others')
    await save()
    expect((await saves()).at(-1)!.participants).toEqual([
      { person_id: 'olena', role: 'principal' },
      { person_id: 'ivan', role: 'godparent' },
    ])
  })

  it('goes by its own save when it is opened again before the page has loaded it', async () => {
    await openEvent()
    await type('Note', 'One')
    savedMeanwhile({})
    server.record = { ...server.record, version: V1 }
    const answers = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const answered = await answers(input, init)
      if (init?.method === 'PATCH' && answered.ok) {
        savedMeanwhile({ note: 'One' })
        return Response.json(server.record)
      }
      return answered
    })
    await save()
    ;(wrapper!.vm as unknown as Sheet).open({ eventId: 'baptism' })
    await flushPromises()
    expect(field('Note').value).toBe('One')
    await type('Note', 'Two')
    await save()
    expect((await saves()).at(-1)).toEqual({ note: 'Two', seen_version: V2 })
    expect(document.body.textContent).not.toContain('You changed this')
  })

  it('goes by the page once that holds somebody’s later version', async () => {
    await openEvent()
    await type('Note', 'One')
    await save()
    // Saved as the first version's successor; then the page loads what bob wrote after it.
    const later = { ...baptism, note: 'Bob’s', version: '2026-12-22T12:00:00Z' }
    await wrapper!.setProps({ person: withEvents(later) } as never)
    ;(wrapper!.vm as unknown as Sheet).open({ eventId: 'baptism' })
    await flushPromises()
    expect(field('Note').value).toBe('Bob’s')
  })

  it('tells the page around, once closed, that a newer version was loaded', async () => {
    await openEvent()
    await type('Note', 'x')
    savedMeanwhile({ note: 'x' })
    await save()
    await press('Load the newer version')
    // Bob wrote the very same: there is nothing to put back.
    expect(dialogText()).toContain('It already says what you typed.')
    expect(wrapper!.emitted('newer')).toBeUndefined()
    await press('Cancel')
    expect(wrapper!.emitted('newer')).toHaveLength(1)

    // Opened again before the page has loaded it: the version the form showed, not the old one.
    ;(wrapper!.vm as unknown as Sheet).open({ eventId: 'baptism' })
    await flushPromises()
    await type('Note', 'y')
    await save()
    expect((await saves()).at(-1)).toEqual({ note: 'y', seen_version: V2 })
  })
})

// -- a family ------------------------------------------------------------------------------

it('a family: the partner to remove is the one shown, never the one who took their place', async () => {
  const someone = (id: string, name_: string) => ({
    id,
    display_name: name_,
    given: name_.split(' ')[0],
    surname: name_.split(' ')[1],
    lifespan: '',
    sex: 'unknown',
    portrait_url: null,
  })
  const record = {
    id: 'family',
    version: V1,
    partner1: someone('petro', 'Petro Kovalenko'),
    partner2: someone('hanna', 'Hanna Shevchuk'),
    kind: 'married',
    note: null,
    children: [],
    marriage: null,
    divorce: null,
    ended: false,
    events: [],
    citations: [],
    media: [],
  }
  server = { route: '/families/family', record }
  await open(FamilyEditorDrawer, { familyId: 'family' })
  savedMeanwhile({ partner2: someone('olha', 'Olha Bondar') })
  await press('Remove Hanna Shevchuk from the family')
  expect(await saves()).toEqual([{ partner2_id: null, seen_version: V1 }])
  expect(dialogText()).toContain('Changed by bob')
  expect(dialogText()).toContain('Your last change was not saved.')

  await press('Load the newer version')
  expect(dialogText()).toContain('Olha Bondar')
  expect(dialogText()).not.toContain('Hanna Shevchuk')
  await press('Remove Olha Bondar from the family')
  expect((await saves()).at(-1)).toEqual({ partner2_id: null, seen_version: V2 })
})
