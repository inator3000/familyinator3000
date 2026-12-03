import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createRequire } from 'node:module'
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

import { ActionMenu, Modal } from '@inator/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { MediaRef, Person, User } from '../../src/api/contracts'
import { useAuthStore } from '../../src/stores/auth'
import FamilyEditorDrawer from '../../src/components/FamilyEditorDrawer.vue'
import UploadDrawer from '../../src/components/UploadDrawer.vue'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import PersonView from '../../src/views/people/PersonView.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { failOnce, tryAgain } from '../support/loadRetry'
import { whileAnImportRuns } from '../support/archiveBusy'
import { device, expectNoTooltip } from '../support/tooltips'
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
    partner: summary({
      id: `p-${family_id}`,
      display_name: partner,
      given: partner,
      sex: 'female',
    }),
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
      { path: '/people/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(`/people/${record.id}${query}`)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

/** The Relatives card. */
function relativesCard(): HTMLElement {
  return [...document.body.querySelectorAll<HTMLElement>('.ik-card')].find(
    (card) => card.querySelector('.ik-card__title')?.textContent === 'Relatives',
  )!
}
const relativeRows = () => [...relativesCard().querySelectorAll<HTMLElement>('.ik-row')]
const rowName = (row: HTMLElement) =>
  row.querySelector('.fam-row-title')?.textContent?.replace(/\s+/g, ' ').trim()
/** The Relatives card's sections: each one's header line, its title and its person rows. */
function sections() {
  return [...relativesCard().querySelectorAll<HTMLElement>('.person-rel__section')].map(
    (element) => {
      const head = element.firstElementChild as HTMLElement
      return {
        element,
        head,
        title: head.querySelector('.inator-eyebrow')?.textContent?.trim() ?? '',
        rows: [...element.querySelectorAll<HTMLElement>('.ik-row')],
      }
    },
  )
}
function section(title: string) {
  const found = sections().find((item) => item.title === title)
  expect(found, title).toBeDefined()
  return found!
}
/** The section of the family with ``partner``: the one whose first row is theirs. */
function familyOf(partner: string) {
  const found = sections().find((item) => item.rows[0] && rowName(item.rows[0]) === partner)
  expect(found, partner).toBeDefined()
  return found!
}

const named = (name: string) =>
  document.body.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)
/** The header's actions: the desktop's row, or the phone's corner. */
const head = () =>
  document.body.querySelector<HTMLElement>('.person-head__actions, .person-head__corner')!
const headMenu = () => {
  const menus = wrapper!
    .findAllComponents(ActionMenu)
    .filter((menu) => menu.props('ariaLabel') === 'More actions')
  expect(menus).toHaveLength(1)
  return menus[0]!
}
const menuLabels = () =>
  (headMenu().props('options') as { label: string }[]).map((option) => option.label)
/** Picks an action from the header's "..." menu. */
const choose = (key: string) => {
  const option = (headMenu().props('options') as { key: string }[]).find((item) => item.key === key)
  expect(option, key).toBeDefined()
  headMenu().vm.$emit('select', key, option)
}
/** A phone: every kit and app media query for a narrow screen matches. */
function phone() {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: /max-width/.test(query),
    media: query,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
  }))
}
function asViewer() {
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000b',
    username: 'viewer',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'viewer' }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
}
/** The open event form's title, or null while none is open. */
const eventSheet = () =>
  wrapper!
    .findAllComponents(Modal)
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
  vi.unstubAllGlobals()
})

describe('the person page’s actions', () => {
  it('keeps the page header actions visibly framed at rest', async () => {
    await open()
    const sheet = document.createElement('style')
    sheet.textContent = readFileSync(
      createRequire(import.meta.url).resolve('@inator/ui-kit/style/core.css'),
      'utf8',
    )
    document.head.append(sheet)
    try {
      for (const label of ['Open in tree', 'Edit']) {
        const action = head().querySelector(`[aria-label="${label}"]`)!
        expect(getComputedStyle(action).borderTopWidth).toBe('1px')
        expect(getComputedStyle(action).borderTopColor).not.toMatch(
          /^(?:transparent|#0000|rgba\(0, 0, 0, 0\))$/,
        )
      }
    } finally {
      sheet.remove()
    }
  })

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
    const rows = [...document.body.querySelectorAll<HTMLElement>('.person-rel .ik-row')]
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
    expect(target).toBe('/people/lev')
  })

  it('makes each source’s row a link to the source', async () => {
    const book = sourceRef(1, 'Metric book of Velyki Sorochyntsi')
    await open('', (person) => {
      person.sources = [personSource(book, [])]
    })
    const links = [...document.body.querySelectorAll('.person-sources a.ik-row__main')]
    expect(links.map((link) => link.getAttribute('href'))).toEqual([`/sources/${book.id}`])
  })

  // Misaka 18973: a profile opens in a new tab. Each relative's row is a real link, so
  // Cmd/Ctrl+click, a middle click and a long press work as on any link.
  it('makes every relative’s row a link to their profile, its pencil outside it', async () => {
    await open()
    const rows = [...document.body.querySelectorAll<HTMLElement>('.person-rel .ik-row')]
    expect(rows.length).toBeGreaterThan(0)
    for (const row of rows) {
      const links = row.querySelectorAll('a.ik-row__main')
      expect(links.length, row.textContent ?? '').toBe(1)
      expect(links[0]!.getAttribute('href')).toMatch(/^\/people\/[\w-]+$/)
      expect(links[0]!.querySelector('button, a')).toBeNull()
    }
  })

  it('turns Edit off while an import runs', async () => {
    await open()
    await whileAnImportRuns(async () => {
      expect(named('Edit')!.disabled).toBe(true)
      named('Edit')!.click()
      await flushPromises()
      expect(wrapper!.findComponent(EditPersonDrawer).props('show')).toBe(false)
    })
  })

  // Misaka 20859: a tap on a phone left the tooltip standing over the page.
  it('leaves no tooltip standing after a tap on Open in tree or Edit', async () => {
    device({ hover: false })
    await open()
    await expectNoTooltip(head().querySelector('a[aria-label="Open in tree"]')!)
    await expectNoTooltip(named('Edit')!)
  })

  it('names Open in tree and Edit in a tooltip to a mouse', async () => {
    device({ hover: true })
    await open()
    expect(head().querySelector('a[aria-label="Open in tree"]')?.getAttribute('title')).toBe(
      'Open in tree',
    )
    expect(named('Edit')?.getAttribute('title')).toBe('Edit')
  })

  it('opens the tree from the header, and the "..." menu does not offer it twice', async () => {
    await open()
    const link = head().querySelector('a[aria-label="Open in tree"]')
    expect(link?.getAttribute('href')).toBe(`/tree?focus=${record.id}`)
    expect(menuLabels()).not.toContain('Open in tree')
    expect(menuLabels()).toContain('Delete person')
  })

  // Misaka 19511: «add relative в профілі в топі прибери, open in tree і edit зроби просто
  // іконками»; «на мобільному ці кнопки сховай в ... і ... перенеси в кут карточки».
  it('heads a desktop page with the close family heart, Open in tree and Edit, and no Add relative', async () => {
    await open()
    const icons = [...head().querySelectorAll<HTMLElement>('a, button')]
      .filter((element) => !element.closest('[popover], dialog'))
      .map((element) => ({
        name: element.getAttribute('aria-label'),
        text: element.textContent?.trim(),
      }))
    expect(icons).toEqual([
      { name: 'Add to close family', text: '' },
      { name: 'Open in tree', text: '' },
      { name: 'Edit', text: '' },
      { name: 'More actions', text: '' },
    ])
    expect(head().textContent).not.toContain('Add relative')
    named('Edit')!.click()
    await flushPromises()
    expect(wrapper!.findComponent(EditPersonDrawer).props('show')).toBe(true)
  })

  it('sets the home person from the "..." menu, which then offers it no more', async () => {
    await open()
    expect(head().querySelector('[aria-label="More actions"]')?.getAttribute('aria-expanded')).toBe(
      'false',
    )
    expect(menuLabels()).toEqual([
      'Set as home person',
      'Merge into another person…',
      'Delete person',
    ])
    const put = vi.fn()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const request = input instanceof Request ? input : null
      const method = request?.method ?? init?.method ?? 'GET'
      if (String(request?.url ?? input).endsWith('/api/me/home-person') && method === 'PUT') {
        put(await (request ? request.json() : JSON.parse(String(init?.body))))
        return Response.json({ person: summary({ id: record.id }) })
      }
      return respond(input)
    })
    choose('home')
    await flushPromises()
    expect(put).toHaveBeenCalledWith({ person_id: record.id })
    expect(head().closest('.person-head')!.textContent).toContain('Home person')
    expect(menuLabels()).not.toContain('Set as home person')
  })

  it('keeps every action but the close family heart in the "..." menu in the card’s corner on a phone', async () => {
    phone()
    await open()
    const card = document.body.querySelector<HTMLElement>('.person-head')!
    // Every control in the header but the place links under the dates.
    const buttons = [
      ...card.querySelectorAll<HTMLElement>('.person-head__row a, .person-head__row button'),
    ].filter((element) => !element.closest('.person-head__places, [popover], dialog'))
    expect(buttons.map((element) => element.getAttribute('aria-label'))).toEqual([
      'Add to close family',
      'More actions',
    ])
    expect(card.textContent).not.toContain('Add relative')
    expect(menuLabels()).toEqual([
      'Open in tree',
      'Edit',
      'Set as home person',
      'Merge into another person…',
      'Delete person',
    ])
    let target = ''
    router.beforeEach((to) => {
      target = to.fullPath
      return false
    })
    choose('tree')
    await flushPromises()
    expect(target).toBe(`/tree?focus=${record.id}`)
    choose('edit')
    await flushPromises()
    expect(wrapper!.findComponent(EditPersonDrawer).props('show')).toBe(true)
  })

  it('offers a viewer only the tree, their own close family and home person, on a desktop and a phone', async () => {
    asViewer()
    await open()
    expect(
      [...head().querySelectorAll('a, button')]
        .filter((element) => !element.closest('[popover], dialog'))
        .map((x) => x.getAttribute('aria-label')),
    ).toEqual(['Add to close family', 'Open in tree', 'More actions'])
    expect(menuLabels()).toEqual(['Set as home person'])
    wrapper!.unmount()
    phone()
    await open()
    expect(menuLabels()).toEqual(['Open in tree', 'Set as home person'])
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
    for (const name of [
      'Edit birth',
      'Edit marriage',
      "Edit parents' family",
      'Edit family with Hanna Kovalenko',
    ]) {
      const button = named(name)
      expect(button, name).not.toBeNull()
      expect(button!.textContent?.trim(), name).toBe('')
    }
    named('Edit birth')!.click()
    await flushPromises()
    expect(eventSheet()).toBe('Edit birth')
  })

  // Misaka 19357: «edit parent family і edit family, якось в одному місці». Each family's pencil
  // ends its section's header, never a person's row, and opens that family, not the partner.
  it('edits each family from the pencil on its section’s header, which opens that family', async () => {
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
    const olha = familyOf('Olha Kovalenko')
    expect(olha.rows.map(rowName)).toEqual(['Olha Kovalenko', 'Ivan Kovalenko'])
    const pencil = named('Edit family with Olha Kovalenko')!
    expect(olha.head.contains(pencil)).toBe(true)
    // No person row carries a pencil; the partner's row keeps its living dot.
    for (const row of relativeRows()) expect(row.querySelector('button')).toBeNull()
    expect(olha.rows[0]!.querySelector('[aria-label="Living"]')).not.toBeNull()
    pencil.click()
    await flushPromises()
    const editor = wrapper!.findComponent(FamilyEditorDrawer)
    expect(editor.props('show')).toBe(true)
    expect(editor.props('familyId')).toBe(OLHA_FAMILY)
    expect(target).toBe('')
    named('Edit family with Hanna Kovalenko')!.click()
    await flushPromises()
    expect(editor.props('familyId')).toBe(HANNA_FAMILY)
    named("Edit parents' family")!.click()
    await flushPromises()
    expect(editor.props('familyId')).toBe(PARENTS_FAMILY)
  })

  it('puts every pencil on a section header, in one column, and none on a line of its own', async () => {
    await open('', (person) => {
      person.relatives.families.push({
        family_id: 'empty',
        kind: 'unknown',
        partner: null,
        marriage: null,
        divorce: null,
        ended: false,
        children: [],
        stepchildren: [],
        citations: [],
      } as never)
    })
    const pencils = [...relativesCard().querySelectorAll<HTMLButtonElement>('button')].filter(
      (button) => button.getAttribute('aria-label')?.startsWith('Edit'),
    )
    expect(pencils.map((button) => button.getAttribute('aria-label'))).toEqual([
      "Edit parents' family",
      'Edit family with Hanna Kovalenko',
      'Edit family with Olha Kovalenko',
      'Edit family',
    ])
    // Each shares its line with the section's name: a pencil never stands alone.
    const headings = pencils.map((button) => button.parentElement!.textContent?.trim())
    expect(headings).toEqual(['Parents', 'Wife', 'Wife', 'Family'])
  })

  // Misaka 19771 on #99 («тут можеш зробити як думаєш буде краще»): a family's section is
  // headed by the partner's role, as the parents' is («Parents»); the partner's row names them.
  it('heads each family with the partner’s role, and the partner’s row with the name', async () => {
    await open('', (person) => {
      const [hanna, olha] = person.relatives.families as unknown as {
        kind: string
        partner: { sex: string; display_name: string }
        children: unknown[]
      }[]
      olha!.partner.sex = 'unknown'
      const again = (id: string, name: string, sex: string, kind: string) => ({
        ...structuredClone(hanna!),
        family_id: id,
        kind,
        marriage: null,
        partner: summary({ id: `p-${id}`, display_name: name, given: name, sex: sex as never }),
      })
      person.relatives.families.push(
        again('f-roman', 'Roman', 'male', 'married') as never,
        again('f-iryna', 'Iryna', 'female', 'partners') as never,
        again('f-taras', 'Taras', 'male', 'unknown') as never,
        {
          ...again('f-alone', 'x', 'male', 'unknown'),
          partner: null,
          children: [
            {
              person: summary({ id: 'daryna', display_name: 'Daryna', given: 'Daryna' }),
              relation: 'birth',
            },
          ],
        } as never,
      )
    })
    const families = sections().slice(1)
    expect(families.map((item) => [item.title, item.rows[0] && rowName(item.rows[0])])).toEqual([
      ['Wife', 'Hanna Kovalenko'],
      ['Spouse', 'Olha Kovalenko'], // married, sex unknown
      ['Husband', 'Roman Kovalenko'],
      ['Partner', 'Iryna Kovalenko'], // not married
      ['Partner', 'Taras Kovalenko'], // union unknown
      ['Children', 'Daryna Kovalenko'],
    ])
    expect(relativesCard().textContent).not.toContain('Family with')
  })

  // Misaka 19771 on #99: on a phone nothing hovers, so a quiet link (the marriage line, an
  // event's place) shows a faint dotted underline; where a pointer hovers, none until hovered.
  it('dots the quiet links’ underline where nothing hovers, and only there', async () => {
    await open()
    const style = document.createElement('style')
    style.textContent = readFileSync(
      resolve(import.meta.dirname, '../../src/styles/family.css'),
      'utf8',
    )
    document.head.append(style)
    const decoration = (link: Element) => {
      const computed = getComputedStyle(link)
      return `${computed.textDecorationLine || 'none'} ${computed.textDecorationStyle || 'solid'}`
    }
    const links = () => [
      familyOf('Hanna Kovalenko').element.querySelector('a[href^="/events/"]')!,
      ...document.body.querySelectorAll('a.fam-quiet-link[href^="/places/"]'),
    ]
    try {
      expect(links()).toHaveLength(4)
      for (const link of links()) expect(decoration(link)).toBe('none solid')
      vi.spyOn(navigator, 'maxTouchPoints', 'get').mockReturnValue(5) // a touch screen
      document.head.append(style) // the computed styles are cached until the sheets change
      for (const link of links()) expect(decoration(link)).toBe('underline dotted')
    } finally {
      style.remove()
    }
  })

  // Misaka 19357: «розділити Children і brothers/sisters».
  it('lists brothers and sisters in their own last section, never under a family', async () => {
    const sibling = (id: string, given: string, kind: string, sex = 'male') => ({
      person: summary({ id, display_name: `${given} Kovalenko`, given, sex: sex as never }),
      family_id: PARENTS_FAMILY,
      kind,
      role_uk: '',
      through: [],
    })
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
              person: summary({ id: 'daryna', display_name: 'Daryna', given: 'Daryna' }),
              relation: 'birth',
            },
          ],
          stepchildren: [],
          citations: [],
        },
      ] as never
      person.relatives.siblings = [
        sibling('stepan', 'Stepan', 'full'),
        sibling('marta', 'Marta', 'half', 'female'),
      ] as never
    })
    const titles = sections().map((item) => item.title)
    expect(titles).toEqual(['Parents', 'Children', 'Brothers and sisters'])
    expect(section('Children').rows.map(rowName)).toEqual(['Daryna Kovalenko'])
    const siblings = section('Brothers and sisters').rows
    expect(siblings.map(rowName)).toEqual(['Stepan Kovalenko', 'Marta Kovalenko'])
    expect(siblings[1]!.textContent).toContain('Half-sister')
  })

  it('keeps the Parents section for «Add father» and «Add mother» when no parent is recorded', async () => {
    await open('', (person) => {
      person.relatives.parents = []
      person.missing_parents = { family_id: null, missing: 2, father: true, mother: true } as never
    })
    const parents = section('Parents')
    expect(parents.head.querySelector('button')).toBeNull()
    const adds = [...parents.element.querySelectorAll('button')].map((b) => b.textContent?.trim())
    expect(adds).toEqual(['Add father', 'Add mother'])
  })

  it('tells a viewer of a person with no relatives just that, with no empty section', async () => {
    useAuthStore().applyUser({
      id: '019f0000-0000-7000-8000-00000000000b',
      username: 'viewer',
      email: null,
      avatar_url: null,
      locale: 'en',
      is_admin: false,
      workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'viewer' }],
      default_workspace_id: WORKSPACE,
    } as unknown as User)
    await open('', (person) => {
      person.relatives.parents = []
      person.relatives.families = []
      person.missing_parents = { family_id: null, missing: 2, father: true, mother: true } as never
    })
    expect(sections()).toEqual([])
    expect(relativesCard().querySelector('button')).toBeNull()
    expect(relativesCard().textContent).toContain('No relatives recorded yet.')
    expect(relativesCard().textContent).not.toContain('add ')
  })

  it('shows a viewer the relatives without a "+", a pencil or "Add mother"', async () => {
    useAuthStore().applyUser({
      id: '019f0000-0000-7000-8000-00000000000b',
      username: 'viewer',
      email: null,
      avatar_url: null,
      locale: 'en',
      is_admin: false,
      workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'viewer' }],
      default_workspace_id: WORKSPACE,
    } as unknown as User)
    await open()
    expect(relativeRows().length).toBeGreaterThan(0)
    expect(relativesCard().querySelector('button')).toBeNull()
    expect(relativesCard().textContent).toContain('No marriage recorded')
    expect(relativesCard().querySelector('a[href^="/events/"]')).not.toBeNull()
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

  // Misaka 19357: «Edit marriage - давай кнопку приберем, а Married зробимо посиланням».
  it('writes a family’s marriage as a line with its place, its words a link to the event', async () => {
    await open()
    const lines = [...document.body.querySelectorAll('.fam-family-events__line')].map((line) =>
      line.textContent?.replace(/\s+/g, ' ').trim(),
    )
    expect(lines).toEqual([
      'Married 12 Jun 1947 · Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
      'No marriage recorded',
    ])
    const marriage = record.events.find((event) => event.type === 'marriage')!
    const link =
      familyOf('Hanna Kovalenko').element.querySelector<HTMLAnchorElement>('a[href^="/events/"]')!
    expect(link.textContent?.replace(/\s+/g, ' ').trim()).toBe('Married 12 Jun 1947')
    expect(link.getAttribute('href')).toBe(`/events/${marriage.id}`)
    // No button edits the marriage from here: its page does.
    expect(familyOf('Hanna Kovalenko').element.querySelector('button')).toBe(
      familyOf('Hanna Kovalenko').head.querySelector('button'),
    )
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
      person.suggestions = [{ key: 'names-source', kind: 'names_source', count: 1 }]
    })
    const sheet = wrapper!
      .findAllComponents(Modal)
      .find((popup) => popup.props('show') && popup.props('title') === 'Edit person')
    expect(sheet).toBeDefined()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('ignores a suggestion the record no longer has', async () => {
    await open('?suggest=names-source')
    expect(wrapper!.findAllComponents(Modal).filter((popup) => popup.props('show'))).toEqual([])
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('opens the upload for "Add photo", and only the photos for "Date a photo"', async () => {
    const scrolled: string[] = []
    vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(function (this: Element) {
      scrolled.push(this.id)
    })
    await open('?suggest=photo', (person) => {
      person.photo = 'old'
      person.suggestions = [{ key: 'photo', kind: 'photo', photo: 'old' }]
    })
    const upload = wrapper!.findComponent(UploadDrawer)
    expect(upload.props('show')).toBe(true)
    expect(scrolled).toEqual(['person-photos'])
    wrapper!.unmount()
    wrapper = null

    scrolled.length = 0
    await open('?suggest=photo', (person) => {
      person.photo = 'undated'
      person.suggestions = [{ key: 'photo', kind: 'photo', photo: 'undated' }]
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
      (button) => !button.closest('dialog:not([open])') && button.textContent?.trim() === 'Save',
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
        record = {
          ...record,
          ...body,
          sex_hint: null,
          suggestions: record.suggestions.filter((item) => item.kind !== 'sex'),
        }
      }
      return respond(input)
    })
    await open('', (person) => {
      person.sex = 'unknown'
      person.sex_hint = { sex: 'male', patronymic: 'Іванович' }
      person.suggestions = [
        { key: 'sex', kind: 'sex', sex_hint: person.sex_hint, dismissable: true },
      ]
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
        record = {
          ...record,
          ...body,
          sex_hint: null,
          suggestions: record.suggestions.filter((item) => item.kind !== 'sex'),
        }
      }
      return respond(input)
    })
    await open('?suggest=sex', (person) => {
      person.sex = 'unknown'
      person.sex_hint = null
      person.suggestions = [{ key: 'sex', kind: 'sex', sex_hint: null, dismissable: true }]
    })
    await flushPromises()
    expect(patches).toEqual([])
    expect(router.currentRoute.value.query).toEqual({})
    expect(document.body.textContent).toContain('Set sex')
  })

  // Misaka 19468: a suggestion that is true and still does not apply goes for good.
  it('hides «Set sex» for good with Keep unknown, and never sets the sex', async () => {
    const answers: unknown[] = []
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
      if (url.pathname === `/api/people/${record.id}/not-needed`) {
        answers.push(JSON.parse(String(init?.body)))
        record = { ...record, suggestions: [] }
        return Response.json(record)
      }
      return respond(input)
    })
    await open('', (person) => {
      person.sex = 'unknown'
      person.suggestions = [{ key: 'sex', kind: 'sex', sex_hint: null, dismissable: true }]
    })
    const keep = [...document.body.querySelectorAll<HTMLButtonElement>('.fam-suggest button')].find(
      (b) => b.textContent?.trim() === 'Keep unknown',
    )!
    keep.click()
    await flushPromises()
    expect(answers).toEqual([{ kind: 'sex' }])
    expect(document.body.textContent).not.toContain('Set sex')
    expect(mocks.fetcher.mock.calls.filter(([, options]) => options?.method === 'PATCH')).toEqual(
      [],
    )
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
      person.suggestions = [{ key: 'birth', kind: 'birth', event_id: birth.id }]
    })
    const add = [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent?.trim() === 'Add birth',
    )!
    add.click()
    await flushPromises()
    expect(eventSheet()).toBe('Edit birth')
  })
})
