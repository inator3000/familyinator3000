import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The family editor inside says what it did in a message (the app's provider).
vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { ActionMenu, ModalCard } from '@inator/ui-kit'
import { setTokensFromResponse } from '../../src/api/client'
import type { MediaRef, Person, User } from '../../src/api/contracts'
import { useAuthStore } from '../../src/stores/auth'
import FamilyEditorDrawer from '../../src/components/FamilyEditorDrawer.vue'
import UploadDrawer from '../../src/components/UploadDrawer.vue'
import PersonView from '../../src/views/people/PersonView.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { failOnce, tryAgain } from '../support/loadRetry'
import { sorochyntsiAt } from '../support/placePickerFixtures'
import {
  dateOf,
  personEvent,
  personRecord,
  personSource,
  sourceRef,
  summary,
} from '../support/proofFixtures'

const HANNA_FAMILY = '01a1556d-f000-7000-8000-000000000001'
const OLHA_FAMILY = '01a1556d-f000-7000-8000-000000000002'
const PARENTS_FAMILY = '01a1556d-f000-7000-8000-000000000003'
const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'

let record: Person
let wrapper: ReturnType<typeof mount> | null = null
let router: ReturnType<typeof createRouter>

function photo(id: string, title: string): MediaRef {
  return {
    id,
    kind: 'photo',
    title,
    date: null,
    place: null,
    content_type: 'image/jpeg',
    width: 800,
    height: 600,
    thumbnail_url: `/api/media/${id}/thumbnail`,
    preview_url: `/api/media/${id}/preview`,
    file_url: `/api/media/${id}/file`,
    link_id: `link-${id}`,
    position: 0,
    region: null,
  } as MediaRef
}

/** Mykola with a parents' family, a marriage with a date and a place, a partner with no
 *  marriage recorded, an event at a place, and two photos. */
function mykola(): Person {
  const base = personRecord({ id: mykolaTree.focus_id })
  const marriage = personEvent({
    type: 'marriage',
    date: dateOf(1947, '12 Jun 1947'),
    place: sorochyntsiAt(),
    family: { id: HANNA_FAMILY, partner_id: 'hanna', partner_name: 'Hanna Kovalenko' },
    participants: [{ family_id: HANNA_FAMILY, person_id: null, role: 'principal' }],
  } as never)
  const birth = personEvent({ type: 'birth', date: dateOf(1921), place: sorochyntsiAt() })
  const family = (family_id: string, partner: string, married: boolean) => ({
    family_id,
    kind: 'married',
    partner: summary({ id: `p-${family_id}`, display_name: partner, given: partner }),
    marriage: married
      ? { event_id: marriage.id, date: marriage.date, place: sorochyntsiAt(), place_text: null }
      : null,
    divorce: null,
    ended: false,
    children: [],
    stepchildren: [],
    citations: [],
  })
  return {
    ...base,
    events: [birth, marriage],
    relatives: {
      parents: [
        {
          family_id: PARENTS_FAMILY,
          parents: [{ person: summary({ display_name: 'Petro Kovalenko' }), relation: 'birth' }],
          citations: [],
        },
      ],
      families: [family(HANNA_FAMILY, 'Hanna', true), family(OLHA_FAMILY, 'Olha', false)],
      siblings: [],
      step_parents: [],
    },
    missing_parents: { family_id: PARENTS_FAMILY, missing: 1, father: false, mother: true },
    media: [photo('m1', 'Wedding'), photo('m2', 'House')],
    places: [
      {
        id: sorochyntsiAt().id,
        name: 'Velyki Sorochyntsi',
        full_name: 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
        type: 'settlement',
      },
    ],
  } as unknown as Person
}

function respond(input: unknown): Response {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/tree')
    return Response.json({ ...mykolaTree, mode: 'family', total: mykolaTree.people.length })
  if (url.pathname === '/api/me/tree-settings')
    return Response.json({ mode: 'all', newer_on_top: true, family_sides: true })
  if (url.pathname === '/api/me/home-person') return Response.json({ person: null })
  if (url.pathname === `/api/people/${record.id}`) return Response.json(record)
  if (url.pathname === `/api/people/${record.id}/relatives`)
    return Response.json(
      {
        person: summary({ id: 'taras', display_name: 'Taras Kovalenko' }),
        family: { warnings: [] },
      },
      { status: 201 },
    )
  if (url.pathname.startsWith('/api/families/'))
    return Response.json({ detail: 'not here' }, { status: 404 })
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

async function open(query = '', change: (person: Person) => void = () => {}) {
  record = mykola()
  change(record)
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/person/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(`/person/${record.id}${query}`)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

const named = (name: string) =>
  document.body.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)
/** The open event form's title, or null while none is open. */
const eventSheet = () =>
  wrapper!
    .findAllComponents(ModalCard)
    .find((popup) => popup.props('show') && popup.props('subtitle') === record.display_name)
    ?.props('title') ?? null

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => respond(input))
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  // An editor: the page offers what it adds and edits.
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'editor',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'editor' }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.restoreAllMocks()
})

describe('the person page’s actions', () => {
  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the person could not be loaded, and shows them after', async () => {
    failOnce(mocks.fetcher, `/people/${mykola().id}`)
    await open()
    expect(document.body.querySelector('h1')).toBeNull()
    await tryAgain()
    expect(document.body.querySelector('h1')?.textContent).toContain(mykola().display_name)
  })

  it('lists a step-parent under the parents and stepchildren in the family, each a link', async () => {
    const oksana = summary({ id: 'oksana', display_name: 'Oksana Hnatiuk', given: 'Oksana' })
    const stepson = summary({ id: 'lev', display_name: 'Lev Bondar', given: 'Lev', sex: 'male' })
    await open('', (person) => {
      person.relatives.step_parents = [
        {
          person: { ...oksana, sex: 'female' },
          parent: summary({ display_name: 'Petro Kovalenko', given: 'Petro' }),
          family_id: 'petro-oksana',
          kind: 'married',
          ended: false,
        },
      ]
      person.relatives.families[0]!.stepchildren = [{ person: stepson, family_id: 'hanna-1' }]
    })
    const rows = [
      ...document.body.querySelectorAll<HTMLElement>('.person-rel .inator-interactive-row'),
    ]
    const row = (name: string) => rows.find((item) => item.textContent?.includes(name))!
    expect(row('Oksana Kovalenko').textContent).toContain("Stepmother · Petro's wife")
    expect(row('Lev Kovalenko').textContent).toContain("Stepson · Hanna's son")
    let target = ''
    router.beforeEach((to) => {
      target = to.fullPath
      return false
    })
    row('Lev Kovalenko').querySelector('a')!.click()
    await flushPromises()
    expect(target).toBe('/person/lev')
  })

  it('makes each source’s row a link to the source', async () => {
    const book = sourceRef(1, 'Metric book of Velyki Sorochyntsi')
    await open('', (person) => {
      person.sources = [personSource(book, [])]
    })
    const links = [
      ...document.body.querySelectorAll('.person-sources a.inator-interactive-row__main'),
    ]
    expect(links.map((link) => link.getAttribute('href'))).toEqual([`/sources/${book.id}`])
  })

  // Misaka 18973: a profile opens in a new tab. Each relative's row is a real link, so
  // Cmd/Ctrl+click, a middle click and a long press work as on any link.
  it('makes every relative’s row a link to their profile, its pencil outside it', async () => {
    await open()
    const rows = [
      ...document.body.querySelectorAll<HTMLElement>('.person-rel .inator-interactive-row'),
    ]
    expect(rows.length).toBeGreaterThan(0)
    for (const row of rows) {
      const links = row.querySelectorAll('a.inator-interactive-row__main')
      expect(links.length, row.textContent ?? '').toBe(1)
      expect(links[0]!.getAttribute('href')).toMatch(/^\/person\/[\w-]+$/)
      expect(links[0]!.querySelector('button, a')).toBeNull()
    }
  })

  it('opens the tree from the header, and the "..." menu does not offer it twice', async () => {
    await open()
    const head = document.body.querySelector('.person-head__actions')!
    const link = [...head.querySelectorAll('a')].find((a) =>
      a.textContent?.includes('Open in tree'),
    )
    expect(link?.getAttribute('href')).toBe(`/tree?focus=${record.id}`)

    const menu = wrapper!.findComponent(ActionMenu)
    const labels = (menu.props('options') as { label: string }[]).map((option) => option.label)
    expect(labels).not.toContain('Open in tree')
    expect(labels).toContain('Delete person')
  })

  it('adds from each card header with a "+" that names what it adds', async () => {
    await open()
    for (const name of ['Add event', 'Add relative', 'Add photos']) {
      const button = named(name)
      expect(button, name).not.toBeNull()
      expect(button!.textContent?.trim(), name).toBe('')
    }
    named('Add event')!.click()
    await flushPromises()
    expect(eventSheet()).toBe('Add event')
  })

  it('edits each event and family with a pencil named after what it edits', async () => {
    await open()
    for (const name of ['Edit birth', 'Edit marriage', "Edit parents' family", 'Edit family']) {
      const button = named(name)
      expect(button, name).not.toBeNull()
      expect(button!.textContent?.trim(), name).toBe('')
    }
    named('Edit birth')!.click()
    await flushPromises()
    expect(eventSheet()).toBe('Edit birth')
  })

  it('edits a family from the pencil in its partner’s row, which opens that family and not the partner', async () => {
    await open('', (person) => {
      person.relatives.families[1]!.partner!.living = true
      person.relatives.families[1]!.children = [
        {
          person: summary({ id: 'ivan', display_name: 'Ivan Kovalenko', given: 'Ivan' }),
          relation: 'birth',
        },
      ] as never
    })
    let target = ''
    router.beforeEach((to) => {
      target = to.fullPath
      return false
    })
    const rows = [
      ...document.body.querySelectorAll<HTMLElement>('.person-rel .inator-interactive-row'),
    ]
    const olha = rows.find((row) => row.textContent?.includes('Olha'))!
    // The partner's line holds their row (with its living dot) and the family's pencil only.
    const line = olha.parentElement!
    const text = (node: HTMLElement) => node.textContent?.replace(/\s+/g, ' ').trim()
    expect(text(line)).toBe(text(olha))
    const pencil = line.querySelector<HTMLButtonElement>('button[aria-label="Edit family"]')
    expect(pencil).not.toBeNull()
    expect(olha.querySelector('[aria-label="Living"]')).not.toBeNull()
    // Not inside the row's own link, which opens the partner.
    expect(olha.querySelector('.inator-interactive-row__main')!.contains(pencil)).toBe(false)
    pencil!.click()
    await flushPromises()
    const editor = wrapper!.findComponent(FamilyEditorDrawer)
    expect(editor.props('show')).toBe(true)
    expect(editor.props('familyId')).toBe(OLHA_FAMILY)
    expect(target).toBe('')
    // A child's row carries no family pencil.
    const ivan = rows.find((row) => row.textContent?.includes('Ivan'))!
    expect(ivan.querySelector('button[aria-label="Edit family"]')).toBeNull()
  })

  it('edits a family with no partner from the pencil on its "Children" line', async () => {
    await open('', (person) => {
      person.relatives.families = [
        {
          family_id: 'single',
          kind: 'unknown',
          partner: null,
          marriage: null,
          divorce: null,
          ended: false,
          children: [
            {
              person: summary({ id: 'ivan', display_name: 'Ivan Kovalenko', given: 'Ivan' }),
              relation: 'birth',
            },
          ],
          stepchildren: [],
          citations: [],
        },
      ] as never
    })
    const eyebrow = [...document.body.querySelectorAll<HTMLElement>('.person-rel *')].find(
      (node) => node.children.length === 0 && node.textContent?.trim() === 'Children',
    )!
    // The eyebrow's own line holds the word and the pencil, nothing else.
    const line = eyebrow.parentElement!
    expect(line.textContent?.trim()).toBe('Children')
    line.querySelector<HTMLButtonElement>('button[aria-label="Edit family"]')!.click()
    await flushPromises()
    const editor = wrapper!.findComponent(FamilyEditorDrawer)
    expect(editor.props('show')).toBe(true)
    expect(editor.props('familyId')).toBe('single')
  })

  it('writes a family’s marriage as a line with its place, whose pencil opens the marriage', async () => {
    await open()
    const lines = [...document.body.querySelectorAll('.fam-family-events__line')].map((line) =>
      line.textContent?.replace(/\s+/g, ' ').trim(),
    )
    expect(lines).toEqual([
      'Married 12 Jun 1947 · Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
      'No marriage recorded',
    ])
    const edit = named('Edit the marriage, 12 Jun 1947')!
    expect(edit.textContent?.trim()).toBe('')
    edit.click()
    await flushPromises()
    expect(eventSheet()).toBe('Edit marriage')
  })

  it('adds a missing marriage from the "+" on that family’s line', async () => {
    await open()
    named('Add marriage')!.click()
    await flushPromises()
    expect(eventSheet()).toBe('Add event')
  })

  it('keeps every record place a quiet link to the place, underlined only when pointed at', async () => {
    await open()
    const places = [...document.body.querySelectorAll<HTMLAnchorElement>('a[href^="/places/"]')]
    // The header's Places and the birth and marriage in Events.
    expect(places.map((link) => link.getAttribute('href'))).toEqual(
      Array(3).fill(`/places/${sorochyntsiAt().id}`),
    )
    for (const place of places) expect(place.classList).toContain('fam-quiet-link')
  })

  // The tree's research panel (#43) sends the suggestions whose actions live on this page.
  it('follows the suggestion the tree sent (?suggest=) once, and drops it from the address', async () => {
    await open('?suggest=names-source', (person) => {
      person.unsourced_names = 1
    })
    const sheet = wrapper!
      .findAllComponents(ModalCard)
      .find((popup) => popup.props('show') && popup.props('title') === 'Edit person')
    expect(sheet).toBeDefined()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('ignores a suggestion the record no longer has', async () => {
    await open('?suggest=names-source')
    expect(wrapper!.findAllComponents(ModalCard).filter((popup) => popup.props('show'))).toEqual([])
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('opens the upload for "Add photo", and only the photos for "Date a photo"', async () => {
    const scrolled: string[] = []
    vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(function (this: Element) {
      scrolled.push(this.id)
    })
    await open('?suggest=photo', (person) => {
      person.photo = 'old'
    })
    const upload = wrapper!.findComponent(UploadDrawer)
    expect(upload.props('show')).toBe(true)
    expect(scrolled).toEqual(['person-photos'])
    wrapper!.unmount()
    wrapper = null

    scrolled.length = 0
    await open('?suggest=photo', (person) => {
      person.photo = 'undated'
    })
    expect(wrapper!.findComponent(UploadDrawer).props('show')).toBe(false)
    expect(scrolled).toEqual(['person-photos'])
  })

  // PR #55 r3: a birth father unlinked from a family that keeps an adoptive mother leaves the
  // family's birth slot empty. The server counts one parent missing there; so does the page.
  it('offers only the parent the server counts missing, and adds them as a birth parent', async () => {
    await open('', (person) => {
      person.relatives.parents = [
        {
          family_id: PARENTS_FAMILY,
          kind: 'married',
          parents: [
            {
              person: summary({ id: 'iryna', display_name: 'Iryna Kovalenko', sex: 'female' }),
              relation: 'adopted',
            },
          ],
          citations: [],
        },
      ] as never
      person.missing_parents = {
        family_id: PARENTS_FAMILY,
        missing: 1,
        father: true,
        mother: false,
      }
    })
    const ghosts = [...document.body.querySelectorAll<HTMLButtonElement>('.person-ghost')]
    expect(ghosts.map((ghost) => ghost.textContent?.trim())).toEqual(['Add father'])
    ghosts[0]!.click()
    await flushPromises()
    const given = document.body.querySelector<HTMLInputElement>('input[placeholder="e.g. Mykola"]')!
    given.value = 'Taras'
    given.dispatchEvent(new Event('input'))
    await flushPromises()
    const save = [...document.body.querySelectorAll('button')].find(
      (button) => button.textContent?.trim() === 'Save',
    )!
    save.click()
    await flushPromises()
    const [input, init] = mocks.fetcher.mock.calls.find(
      ([request, options]) =>
        String(request instanceof Request ? request.url : request).endsWith(
          `/api/people/${record.id}/relatives`,
        ) && (options?.method ?? (request as Request).method) === 'POST',
    )!
    const body = JSON.parse(String(init?.body ?? (await (input as Request).text())))
    // A parent by birth: the server puts them into the birth family's empty slot.
    expect(body).toMatchObject({
      relation: 'parent',
      child_relation: 'birth',
      person: { sex: 'male', names: [{ given: 'Taras' }] },
    })
    expect(body.family_id ?? null).toBeNull()
  })

  // Misaka 19294: «Research suggestions - set sex if missing».
  it('sets an unknown sex in one tap from the suggestions, never by itself', async () => {
    const patches: unknown[] = []
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
      if (url.pathname === `/api/people/${record.id}` && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body))
        patches.push(body)
        record = { ...record, ...body, sex_hint: null }
      }
      return respond(input)
    })
    await open('', (person) => {
      person.sex = 'unknown'
      person.sex_hint = { sex: 'male', patronymic: 'Іванович' }
    })
    const text = () => document.body.textContent ?? ''
    expect(text()).toContain('Male · from the patronymic Іванович.')
    expect(patches).toEqual([])
    const tap = (label: string) =>
      [...document.body.querySelectorAll<HTMLButtonElement>('.fam-suggest button')].find(
        (b) => b.textContent?.trim() === label,
      )
    // The patronymic's choice first; the other one under it.
    expect(
      [...document.body.querySelectorAll('.fam-suggest button')]
        .map((b) => b.textContent?.trim())
        .filter((label) => label === 'Male' || label === 'Female'),
    ).toEqual(['Male', 'Female'])
    tap('Female')!.click()
    await flushPromises()
    expect(patches).toEqual([{ sex: 'female' }])
    expect(text()).not.toContain('Set sex')
  })

  it('never sets a sex from a link: ?suggest=sex only shows the suggestion', async () => {
    const patches: unknown[] = []
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
      // Answered as the server does: the record with that sex and no hint.
      if (url.pathname === `/api/people/${record.id}` && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body))
        patches.push(body)
        record = { ...record, ...body, sex_hint: null }
      }
      return respond(input)
    })
    await open('?suggest=sex', (person) => {
      person.sex = 'unknown'
      person.sex_hint = null
    })
    await flushPromises()
    expect(patches).toEqual([])
    expect(router.currentRoute.value.query).toEqual({})
    expect(document.body.textContent).toContain('Set sex')
  })

  it('opens a birth recorded as a phrase alone for its date from "Add birth"', async () => {
    await open('', (person) => {
      const phrase = {
        ...dateOf(1921),
        start: null,
        phrase: 'before the war',
        display: '(before the war)',
      }
      const birth = person.events.find((event) => event.type === 'birth')!
      birth.date = phrase as never
      person.birth = { event_id: birth.id, date: phrase, place: null, place_text: null } as never
    })
    const add = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent?.trim() === 'Add birth',
    )!
    add.click()
    await flushPromises()
    expect(eventSheet()).toBe('Edit birth')
  })
})
