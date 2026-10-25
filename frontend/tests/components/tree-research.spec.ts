import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ArrowDownOutline, ArrowUpOutline } from '@vicons/ionicons5'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

import type { ResearchItem, SuggestionKind, Tree, TreePerson } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import TreeView from '../../src/views/tree/TreeView.vue'
import archive from '../fixtures/research-hrytsenko.json'
import { personEvent, personName, personRecord } from '../support/proofFixtures'
import { signInAs } from '../support/signIn'

// Research mode on the tree page (#43): complete cards dim, the others count their research
// suggestions (Misaka 19468: every suggestion, not only the gaps), the legend counts groups of
// them and filters by each, everyone drawn with a parent missing gets an "add parents" ghost,
// and the panel lists the person page's suggestions with their actions. The fixture is a
// scratch archive's whole tree; each person's `suggestions` is what the server lists for them
// (the backend's tests hold the tree's kinds to the person page's list and the Dashboard).

const ARCHIVE = archive.tree as unknown as Tree
const idOf = (given: string) => ARCHIVE.people.find((p) => p.given === given)!.id
const nameOf = (id: string) => ARCHIVE.people.find((p) => p.id === id)!.display_name
const OLENA = idOf('Olena')
const HANNA = idOf('Hanna')
const YAKIV = idOf('Yakiv')
/** Has a gap: everyone but these. */
const COMPLETE = ['Daryna', 'Mykhailo', 'Mykola', 'Petro', 'Sofiia']

const SETTINGS = {
  mode: 'all',
  newer_on_top: true,
  family_sides: false,
  ancestors: 6,
  descendants: 4,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: false,
  generation_labels: false,
}

/** What the server answers for /api/tree now (a save may change it). */
let served: Tree

// The server's order of the kinds (SUGGESTION_RULE).
const ORDER: SuggestionKind[] = [
  'conflict',
  'duplicate',
  'source',
  'events_source',
  'names_source',
  'birth',
  'death',
  'parents',
  'photo',
  'sex',
  'patronymic',
  'surname',
]
/** The person with one more suggestion of `kind`, in the server's order. */
function withKind<P extends Pick<TreePerson, 'suggestions'>>(person: P, kind: SuggestionKind): P {
  const kinds = [...person.suggestions, kind].sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b))
  return { ...person, suggestions: kinds }
}
/** The page's list for a drawn person, as the server gives it for their kinds. */
function itemsOf(p: TreePerson): ResearchItem[] {
  let conflict = 0
  let source = 0
  return p.suggestions.map((kind): ResearchItem => {
    if (kind === 'source') {
      // Uncited vitals in the server's order: the birth, then the death.
      const type = source++ === 0 ? 'birth' : 'death'
      return { key: `source-${p.id}-${type}`, kind, event_id: `${p.id}-${type}`, event_type: type }
    }
    if (kind === 'conflict') {
      const type = p.conflicts[conflict++] ?? 'birth'
      return { key: `conflict-${type}`, kind, event_type: type }
    }
    if (kind === 'events_source') return { key: 'events-source', kind, count: p.unsourced_events }
    if (kind === 'names_source') return { key: 'names-source', kind, count: p.unsourced_names }
    if (kind === 'birth') return { key: 'birth', kind, event_id: p.birth?.event_id ?? null }
    if (kind === 'photo') return { key: 'photo', kind, photo: p.photo }
    if (kind === 'sex' || kind === 'surname') return { key: kind, kind, dismissable: true }
    return { key: kind, kind }
  })
}

function calls(path: string, method = 'GET') {
  return mocks.fetcher.mock.calls.filter(([input, init]) => {
    const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
    const verb = ((input instanceof Request ? input.method : init?.method) ?? 'GET').toUpperCase()
    return url.pathname === path && verb === method
  })
}

/** A person's full record: their parents' families from the tree, every name uncited as the
 * tree says, no events. */
function record(id: string) {
  const p = served.people.find((entry) => entry.id === id)!
  const parents = served.families
    .filter((family) => family.children.some((child) => child.person_id === id))
    .map((family) => ({
      family_id: family.id,
      kind: family.kind,
      citations: [],
      parents: [family.partner1_id, family.partner2_id]
        .filter((parent): parent is string => !!parent)
        .map((parent) => ({
          person: served.people.find((entry) => entry.id === parent)!,
          relation: 'birth',
        })),
    }))
  // A birth recorded as a phrase alone is on record, for its sheet.
  const events =
    p.birth && !p.birth.date?.start
      ? [personEvent({ id: p.birth.event_id, type: 'birth', date: p.birth.date })]
      : []
  // What the server says is missing: the birth family's empty slots, by its parents' sexes.
  const birth = parents[0]
  const sexes = (birth?.parents ?? []).map((parent) => parent.person.sex)
  const missing = 2 - sexes.length
  return personRecord({
    ...(p as never),
    names: [personName({ given: p.given, surname: p.surname })],
    suggestions: itemsOf(p),
    events,
    relatives: { step_parents: [], parents, families: [], siblings: [] } as never,
    missing_parents: {
      family_id: birth?.family_id ?? null,
      missing,
      father: missing > 0 && !sexes.includes('male'),
      mother: missing > 0 && !sexes.includes('female'),
    },
  })
}

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
  const method = ((input instanceof Request ? input.method : init?.method) ?? 'GET').toUpperCase()
  if (url.pathname === '/api/me/tree-settings') {
    if (method === 'PATCH') return Response.json({ ...SETTINGS, ...JSON.parse(String(init?.body)) })
    return Response.json(SETTINGS)
  }
  if (url.pathname === '/api/tree') return Response.json(served)
  if (url.pathname === '/api/tree/path') {
    const to = url.searchParams.get('to')!
    return Response.json({
      kinship: served.people.find((p) => p.id === to)!.kinship,
      people: [],
      links: [],
      turn_partners: [],
    })
  }
  const person = url.pathname.match(/^\/api\/people\/([0-9a-f-]{36})$/)?.[1]
  if (person) return Response.json(record(person))
  if (url.pathname === '/api/people')
    return Response.json({ items: [], next_cursor: null, has_more: false, total: 0 })
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const cards = () => [
  ...document.body.querySelectorAll<HTMLElement>('button.fam-node:not(.fam-node--ref)'),
]
const cardOf = (id: string) =>
  cards().find((card) => card.getAttribute('aria-label')?.startsWith(`${nameOf(id)},`))!
const given = (card: HTMLElement) =>
  ARCHIVE.people.find((p) => card.getAttribute('aria-label')!.startsWith(`${p.display_name},`))!
    .given
const lit = () =>
  cards()
    .filter((card) => !card.classList.contains('fam-node--dim'))
    .map(given)
    .sort()
const dimmed = () =>
  cards()
    .filter((card) => card.classList.contains('fam-node--dim'))
    .map(given)
    .sort()
const badge = (id: string) =>
  cardOf(id).querySelector('.fam-node__gaps')?.textContent?.trim() ?? null
const toggle = () =>
  document.body.querySelector<HTMLButtonElement>('[role="toolbar"] [aria-label="Research & edit"]')!
const chips = () =>
  [...document.body.querySelectorAll<HTMLButtonElement>('.fam-research__chip')].map((chip) =>
    [...chip.querySelectorAll('span')].map((part) => part.textContent!.trim()).join(' '),
  )
const chip = (label: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>('.fam-research__chip')].find((c) =>
    c.textContent!.trim().startsWith(label),
  )!
/** Whose "add parents" controls the canvas offers (ghost slots and research pills). */
const ghostsFor = () =>
  [
    ...new Set(
      [...document.body.querySelectorAll<HTMLElement>('.fam-tree button')]
        .map(
          (b) =>
            b
              .getAttribute('aria-label')
              ?.match(/^Add (?:parents|father|mother|parent) of (.+)$/)?.[1],
        )
        .filter((name): name is string => !!name),
    ),
  ].sort()
/** Whose ghost slots the layout draws, and whose stand-in pills. */
const slotsFor = () =>
  [...document.body.querySelectorAll('.fam-node--ghost button')]
    .map((b) => b.getAttribute('aria-label')!.replace(/^Add \w+ of /, ''))
    .filter((name, i, all) => all.indexOf(name) === i)
    .sort()
const pillsFor = () =>
  [...document.body.querySelectorAll('.fam-add-pill')]
    .map((b) => b.getAttribute('aria-label')!.replace(/^Add \w+ of /, ''))
    .sort()
const ghostOf = (id: string) =>
  [...document.body.querySelectorAll<HTMLElement>('.fam-node--ghost')].find((ghost) =>
    ghost
      .querySelector('button')!
      .getAttribute('aria-label')!
      .endsWith(` of ${nameOf(id)}`),
  )!
const button = (text: string) =>
  [...document.body.querySelectorAll<HTMLElement>('button')].find(
    (b) => b.textContent?.trim() === text,
  )
const suggestionTitles = () =>
  [...document.body.querySelectorAll('.fam-panel .fam-suggest .fam-row-title')].map((row) =>
    row.textContent?.trim(),
  )

describe('research mode on the tree page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: Router

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    served = ARCHIVE
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    signInAs('editor')
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/tree', component: TreeView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
        { path: '/', component: { template: '<p>dashboard</p>' } },
      ],
    })
    await router.push(`/tree?focus=${ARCHIVE.focus_id}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }
  async function click(element: HTMLElement) {
    element.click()
    await flushPromises()
  }
  async function select(id: string) {
    await click(cardOf(id))
  }

  it('dims the complete cards and counts the gaps on the others', async () => {
    await open()
    expect(toggle().getAttribute('aria-pressed')).toBe('false')
    expect(dimmed()).toEqual([])
    expect(badge(OLENA)).toBeNull()

    await click(toggle())
    expect(toggle().getAttribute('aria-pressed')).toBe('true')
    expect(dimmed()).toEqual(COMPLETE)
    expect(cards()).toHaveLength(ARCHIVE.people.length)
    // Each card counts its person's suggestions, all of them. Olena: an uncited name, her
    // father only. Khrystyna: uncited events and names, a birth without a date, no parents.
    // Hanna: two births, an uncited death and names.
    expect(badge(OLENA)).toBe('2')
    expect(badge(idOf('Khrystyna'))).toBe('4')
    expect(badge(HANNA)).toBe('3')
    expect(badge(idOf('Mykhailo'))).toBeNull()
    expect(cardOf(OLENA).getAttribute('aria-label')).toContain(
      '2 research suggestions: find a source, add a parent',
    )
  })

  it("counts on the card the panel's suggestions, and its hover lists them", async () => {
    await open()
    await click(toggle())
    for (const id of [OLENA, idOf('Khrystyna'), HANNA, idOf('Iryna')]) {
      await select(id)
      expect(suggestionTitles()).toHaveLength(Number(badge(id)))
    }
    // The hover in short words, one a line; alike ones once, with how many.
    const yakiv = ARCHIVE.people.find((p) => p.id === YAKIV)!
    served = {
      ...ARCHIVE,
      people: ARCHIVE.people.map((p) =>
        p.id === YAKIV ? withKind(withKind(withKind(yakiv, 'source'), 'source'), 'sex') : p,
      ),
    }
    wrapper!.unmount()
    document.body.innerHTML = ''
    await open()
    await click(toggle())
    const hover = cardOf(YAKIV).querySelector('.fam-node__gaps')!.getAttribute('title')
    expect(hover).toBe(
      ['7 research suggestions:', 'Find sources (4)', 'Add birth', 'Add parents', 'Set sex'].join(
        '\n',
      ),
    )
    expect(cardOf(YAKIV).getAttribute('title')).toBe(hover)
    // Two of one kind (an uncited birth and death) count twice, as the panel lists them.
    expect(badge(YAKIV)).toBe('7')
    await select(YAKIV)
    expect(suggestionTitles()).toHaveLength(7)
    expect(cardOf(idOf('Mykhailo')).getAttribute('title')).toBeNull()
  })

  it('counts each gap in the legend, and each count filters', async () => {
    await open()
    expect(chips()).toEqual([])
    await click(toggle())
    // A group nobody drawn has is left out (Photo, Duplicates, …).
    expect(chips()).toEqual([
      'No parents 8',
      'One parent missing 2',
      'No birth date 4',
      'Unsourced 14',
      'Conflicts 1',
    ])

    await click(chip('No birth date'))
    expect(chip('No birth date').getAttribute('aria-pressed')).toBe('true')
    expect(lit()).toEqual(['Khrystyna', 'Liubov', 'Roman', 'Yakiv'])
    await click(chip('Conflicts'))
    expect(chip('No birth date').getAttribute('aria-pressed')).toBe('false')
    expect(lit()).toEqual(['Hanna'])

    // Again: back to every gap.
    await click(chip('Conflicts'))
    expect(chip('Conflicts').getAttribute('aria-pressed')).toBe('false')
    expect(dimmed()).toEqual(COMPLETE)
  })

  // Misaka 19471: Settings turned groups off for the archive; the server leaves their
  // suggestions and the parents' slots out, and the legend says which are off.
  it('leaves out the groups Settings turned off and names them under the chips', async () => {
    const gone: SuggestionKind[] = ['source', 'events_source', 'names_source', 'parents', 'death']
    served = {
      ...ARCHIVE,
      missing_parents: [],
      suggestions_off: ['parents', 'death', 'sources'],
      people: ARCHIVE.people.map((p) => ({
        ...p,
        suggestions: p.suggestions.filter((kind) => !gone.includes(kind)),
      })),
    }
    await open()
    await click(toggle())
    expect(chips()).toEqual(['No birth date 4', 'Conflicts 1'])
    expect(document.body.querySelector('.fam-research__off')?.textContent?.trim()).toBe(
      'Off in Settings: Missing parents, Death date, Sources.',
    )
    expect(ghostsFor()).toEqual([])
    expect(pillsFor()).toEqual([])
    // Yakiv's sources and parents are gone from his count; his birth stays.
    const kept = served.people.find((p) => p.id === YAKIV)!.suggestions
    expect(kept).toContain('birth')
    expect(badge(YAKIV)).toBe(String(kept.length))
  })

  it('names no group under the chips while every group is on', async () => {
    await open()
    await click(toggle())
    expect(chips().length).toBeGreaterThan(0)
    expect(document.body.querySelector('.fam-research__off')).toBeNull()
  })

  it('offers "add parents" on everyone drawn with a parent missing, in research mode only', async () => {
    await open()
    const missing = ARCHIVE.missing_parents
    // Outside the mode the tree is for looking: no ghost, no pill.
    expect(missing.length).toBeGreaterThan(0)
    expect(ghostsFor()).toEqual([])

    await click(toggle())
    expect(ghostsFor()).toEqual(missing.map((entry) => nameOf(entry.person_id)).sort())
    // They stay lit with their people; under a filter of another gap they dim.
    const pill = document.body.querySelector<HTMLElement>('.fam-add-pill')!
    expect(pill.classList.contains('fam-node--dim')).toBe(false)
    await click(chip('Conflicts'))
    expect(pill.classList.contains('fam-node--dim')).toBe(true)

    await click(toggle())
    expect(ghostsFor()).toEqual([])
  })

  it('lists the person page suggestions in the panel, and their actions open the sheets', async () => {
    await open()
    await select(OLENA)
    expect(suggestionTitles()).toEqual([])

    await click(toggle())
    expect(suggestionTitles()).toEqual(['Find a source for a name', 'Add mother'])

    await click(button('Add mother')!)
    expect(document.body.textContent).toContain('Relative of Olena Vasylivna Hrytsenko')
    expect(wrapper!.findComponent(AddPersonDrawer).props('target')).toMatchObject({
      anchor: { id: OLENA },
      relation: 'parent',
      sex: 'female',
    })

    await click(button('Edit names')!)
    expect(document.body.textContent).toContain('Edit person')

    await select(YAKIV)
    expect(suggestionTitles()).toContain('Add birth')
    await click(button('Add birth')!)
    expect(document.body.textContent).toContain('Add event')
  })

  it('says so when "Not a duplicate" fails, and the suggestion stays until it is saved', async () => {
    const twin = { id: YAKIV, display_name: 'Olena Hrytsenko', birth_year: 1931, reason: 'years' }
    let dismissed = false
    let answers = [500, 200]
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
      if (url.pathname === `/api/people/${OLENA}/not-duplicate`) {
        const status = answers.shift()!
        if (status !== 200) return Response.json({ detail: 'down' }, { status })
        dismissed = true
      }
      if (url.pathname.startsWith(`/api/people/${OLENA}`)) {
        const page = record(OLENA)
        const duplicate: ResearchItem = {
          key: `duplicate-${YAKIV}`,
          kind: 'duplicate',
          duplicate: twin as never,
        }
        return Response.json({
          ...page,
          possible_duplicates: dismissed ? [] : [twin],
          suggestions: dismissed ? page.suggestions : [duplicate, ...page.suggestions],
        })
      }
      return reply(input, init)
    })
    await open()
    await click(toggle())
    await select(OLENA)
    expect(suggestionTitles()[0]).toBe('Possible duplicate: Olena Hrytsenko (b. 1931)')

    await click(button('Not a duplicate')!)
    const panel = () => document.body.querySelector('.fam-panel')?.textContent ?? ''
    expect(panel()).toContain('Try again')
    expect(suggestionTitles()[0]).toBe('Possible duplicate: Olena Hrytsenko (b. 1931)')

    await click(button('Not a duplicate')!)
    expect(panel()).not.toContain('Try again')
    expect(suggestionTitles()).not.toContain('Possible duplicate: Olena Hrytsenko (b. 1931)')
    expect(calls(`/api/people/${OLENA}/not-duplicate`, 'POST')).toHaveLength(2)
    answers = []
  })

  // Misaka 19294: «Research suggestions - set sex if missing».
  it('sets an unknown sex in one tap, what the patronymic tells first, and reloads the tree', async () => {
    let sex = 'unknown'
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
      const method = (
        (input instanceof Request ? input.method : init?.method) ?? 'GET'
      ).toUpperCase()
      if (url.pathname === `/api/people/${OLENA}`) {
        if (method === 'PATCH') sex = JSON.parse(String(init?.body)).sex
        const page = record(OLENA)
        const hint = { sex: 'female', patronymic: 'Тарасівна' } as const
        const ask: ResearchItem = { key: 'sex', kind: 'sex', sex_hint: hint, dismissable: true }
        return Response.json({
          ...page,
          sex,
          sex_hint: sex === 'unknown' ? hint : null,
          suggestions: sex === 'unknown' ? [...page.suggestions, ask] : page.suggestions,
        })
      }
      return reply(input, init)
    })
    await open()
    await click(toggle())
    await select(OLENA)
    expect(suggestionTitles()).toContain('Set sex')
    const panel = () => document.body.querySelector('.fam-panel')?.textContent ?? ''
    expect(panel()).toContain('Female · from the patronymic Тарасівна.')
    const before = calls('/api/tree').length

    await click(button('Female')!)
    const [patch] = calls(`/api/people/${OLENA}`, 'PATCH')
    expect(JSON.parse(String(patch![1]?.body))).toEqual({ sex: 'female' })
    expect(suggestionTitles()).not.toContain('Set sex')
    expect(calls('/api/tree').length).toBeGreaterThan(before)
  })

  it('opens the person page at the competing records for "Choose"', async () => {
    await open()
    await click(toggle())
    await select(HANNA)
    expect(suggestionTitles()[0]).toBe('Choose the preferred record')
    await click(button('Choose')!)
    expect(router.currentRoute.value.path).toBe(`/people/${HANNA}`)
    expect(router.currentRoute.value.query).toEqual({ suggest: 'conflict-birth' })
  })

  it('reloads the tree after an action saves, and the counts follow', async () => {
    await open()
    await click(toggle())
    await select(OLENA)
    await click(button('Add mother')!)
    const before = calls('/api/tree').length
    // The server now knows Olena's mother.
    const family = ARCHIVE.missing_parents.find((entry) => entry.person_id === OLENA)!.family_id
    served = {
      ...ARCHIVE,
      missing_parents: ARCHIVE.missing_parents.filter((entry) => entry.person_id !== OLENA),
      people: ARCHIVE.people.map((p) =>
        p.id === OLENA
          ? { ...p, suggestions: p.suggestions.filter((kind) => kind !== 'parents') }
          : p,
      ),
      families: ARCHIVE.families.map((f) =>
        f.id === family ? { ...f, partner2_id: f.partner2_id ?? idOf('Motria') } : f,
      ),
    }
    wrapper!.findComponent(AddPersonDrawer).vm.$emit('saved', ARCHIVE.people[0])
    await flushPromises()
    expect(calls('/api/tree').length).toBe(before + 1)
    expect(chip('One parent missing').textContent).toContain('1')
    expect(toggle().getAttribute('aria-pressed')).toBe('true')
  })

  // Misaka 19294: the desktop legend closes and stays closed; the mode still needs its counts.
  it('shows a closed desktop legend for the mode and closes it again after, unsaved', async () => {
    const legendToggle = () =>
      document.body.querySelector<HTMLElement>('[role="toolbar"] [aria-label="Legend"]')!
    await open()
    await click(document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!)
    expect(document.body.querySelector('.tree-legend')).toBeNull()

    await click(toggle())
    expect(chips().length).toBeGreaterThan(0)
    expect(legendToggle().getAttribute('aria-expanded')).toBe('true')

    await click(toggle())
    expect(document.body.querySelector('.tree-legend')).toBeNull()
    expect(legendToggle().getAttribute('aria-expanded')).toBe('false')

    // × during the mode closes it too, and the mode stays on.
    await click(toggle())
    expect(chips().length).toBeGreaterThan(0)
    await click(document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!)
    expect(document.body.querySelector('.tree-legend')).toBeNull()
    expect(toggle().getAttribute('aria-pressed')).toBe('true')
    await click(toggle())

    // The mode never stored «open»: a reload keeps the legend closed.
    wrapper!.unmount()
    wrapper = null
    document.body.innerHTML = ''
    await open()
    expect(document.body.querySelector('.tree-legend')).toBeNull()
  })

  it('shows a closed desktop legend for a mode turned on at phone width', async () => {
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    try {
      await open()
      await click(document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!)
      happy.setViewport({ width: 390, height: 844 })
      await flushPromises()
      await click(toggle())
      happy.setViewport({ width: 1024, height: 768 })
      await flushPromises()
      expect(toggle().getAttribute('aria-pressed')).toBe('true')
      expect(document.body.querySelector('.tree-legend:not(.tree-legend--mobile)')).not.toBeNull()
      expect(chips().length).toBeGreaterThan(0)
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  it('hides a closed desktop legend again for a mode turned off at phone width', async () => {
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    try {
      await open()
      await click(document.body.querySelector<HTMLElement>('[aria-label="Close the legend"]')!)
      await click(toggle())
      happy.setViewport({ width: 390, height: 844 })
      await flushPromises()
      await click(toggle())
      happy.setViewport({ width: 1024, height: 768 })
      await flushPromises()
      expect(toggle().getAttribute('aria-pressed')).toBe('false')
      expect(document.body.querySelector('.tree-legend')).toBeNull()
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  it('restores everything when it is turned off, and is not saved', async () => {
    await open()
    const before = ghostsFor()
    await click(toggle())
    await click(chip('Unsourced'))
    await select(OLENA)
    await click(toggle())

    expect(toggle().getAttribute('aria-pressed')).toBe('false')
    expect(dimmed()).toEqual([])
    expect(document.body.querySelector('.fam-node__gaps')).toBeNull()
    expect(chips()).toEqual([])
    expect(document.body.querySelector('.tree-legend ul[aria-label="Legend"]')).not.toBeNull()
    expect(suggestionTitles()).toEqual([])
    expect(ghostsFor()).toEqual(before)
    expect(calls('/api/me/tree-settings', 'PATCH')).toEqual([])

    // On again: every gap, no filter left over.
    await click(toggle())
    expect(dimmed()).toEqual(COMPLETE)
    expect(chip('Unsourced').getAttribute('aria-pressed')).toBe('false')
  })

  it('adds ghost slots where the layout has room and pills where it has none', async () => {
    await open()
    const motria = nameOf(idOf('Motria'))
    const taras = nameOf(idOf('Taras'))
    expect(slotsFor()).not.toContain(motria)
    expect(pillsFor()).toEqual([])

    await click(toggle())
    // A great-grandfather's second wife stands in a parents' row: her slot is drawn above her.
    expect(slotsFor()).toContain(motria)
    expect(pillsFor()).not.toContain(motria)
    // A sister's husband has no row of parents to stand in: a pill.
    expect(pillsFor()).toContain(taras)
    expect(slotsFor()).not.toContain(taras)
  })

  it('dims the ghost of someone lit for another gap', async () => {
    // Yakiv: no parents, and (here) a conflict.
    served = {
      ...ARCHIVE,
      people: ARCHIVE.people.map((p) =>
        p.id === YAKIV ? withKind({ ...p, conflict: true, conflicts: ['death'] }, 'conflict') : p,
      ),
    }
    await open()
    await click(toggle())
    expect(ghostOf(YAKIV).classList.contains('fam-node--dim')).toBe(false)
    await click(chip('Conflicts'))
    expect(lit()).toContain('Yakiv')
    expect(ghostOf(YAKIV).classList.contains('fam-node--dim')).toBe(true)
    await click(chip('No parents'))
    expect(ghostOf(YAKIV).classList.contains('fam-node--dim')).toBe(false)
  })

  it('opens a birth recorded as a phrase alone for its date, not a second birth', async () => {
    const khrystyna = idOf('Khrystyna')
    await open()
    await click(toggle())
    await select(khrystyna)
    expect(suggestionTitles()).toContain('Add birth')
    await click(button('Add birth')!)
    expect(document.body.textContent).toContain('Edit birth')
    expect(document.body.textContent).not.toContain('Add event')
  })

  it('keeps a drawn path while Esc closes the event sheet', async () => {
    const khrystyna = idOf('Khrystyna')
    await open()
    await select(khrystyna)
    await click(button('Show path')!)
    expect(document.body.querySelector('.tree-path-banner')).not.toBeNull()
    await click(toggle())
    await click(button('Add birth')!)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(document.body.querySelector('.tree-path-banner')).not.toBeNull()
  })

  it('asks for one parent when the known one is not drawn', async () => {
    // Iryna's mother on record, outside the window: one parent missing, of either sex.
    const iryna = idOf('Iryna')
    served = {
      ...ARCHIVE,
      missing_parents: ARCHIVE.missing_parents.map((entry) =>
        entry.person_id === iryna
          ? { ...entry, missing: 1, family_id: crypto.randomUUID() }
          : entry,
      ),
    }
    await open()
    await click(toggle())
    const pill = document.body.querySelector<HTMLElement>(
      `.fam-add-pill[aria-label$=" of ${nameOf(iryna)}"]`,
    )!
    expect(pill.getAttribute('aria-label')).toBe(`Add parent of ${nameOf(iryna)}`)
    await click(pill)
    expect(wrapper!.findComponent(AddPersonDrawer).props('target')).toMatchObject({
      anchor: { id: iryna },
      relation: 'parent',
      sex: null,
    })
  })

  /** The panel's edit and add actions, by their names (the research suggestions aside). */
  const editActions = () =>
    [...document.body.querySelectorAll<HTMLElement>('.fam-panel button')]
      .filter((b) => !b.closest('.fam-suggest'))
      .map((b) => b.getAttribute('aria-label') ?? b.textContent?.trim() ?? '')
      .filter((label) => /^(Edit |Add \w+ of )|^Edit family/.test(label))
      .map((label) => label.replace(` ${nameOf(OLENA)}`, '').replace(/ of$/, ''))

  it('edits only in research mode: the panel is for looking outside it', async () => {
    await open()
    await select(OLENA)
    // Outside the mode: no pencil, no "Edit family", no quick-add, no ghosts.
    expect(editActions()).toEqual([])
    expect(ghostsFor()).toEqual([])
    // Open profile is a link to the profile.
    expect(
      [...document.body.querySelectorAll('.fam-panel a')].some(
        (a) => a.textContent?.trim() === 'Open profile',
      ),
    ).toBe(true)
    expect(button('Centre here')).toBeDefined()
    expect(button('Show path')).toBeDefined()

    await click(toggle())
    expect(editActions()).toEqual([
      'Edit',
      'Add parent',
      'Add spouse',
      'Add child',
      'Add sibling',
      'Edit family',
    ])
    expect(ghostsFor().length).toBeGreaterThan(0)
    // The quick-add says "Spouse", and the sheet it opens says it too; the record keeps partner.
    expect(
      [...document.body.querySelectorAll('.fam-panel__add')].map((b) => b.textContent?.trim()),
    ).toEqual(['Parent', 'Spouse', 'Child', 'Sibling'])
    await click(
      document.body.querySelector<HTMLElement>(`[aria-label="Add spouse of ${nameOf(OLENA)}"]`)!,
    )
    expect(wrapper!.findComponent(AddPersonDrawer).props('target')).toMatchObject({
      relation: 'partner',
    })
    expect(document.body.textContent).toContain('Add spouse')

    await click(toggle())
    expect(editActions()).toEqual([])
    expect(ghostsFor()).toEqual([])
  })

  it('points the Parent and Child quick-adds where the tree draws them', async () => {
    // Misaka 19073: with "Children above, ancestors below" a parent is added below the card.
    const drawn = (icon: typeof ArrowUpOutline) => mount(icon).element.innerHTML
    const arrow = (label: string) => {
      const svg = [...document.body.querySelectorAll('.fam-panel__add')]
        .find((b) => b.textContent?.trim() === label)!
        .querySelector('svg')!.innerHTML
      return svg === drawn(ArrowUpOutline) ? 'up' : svg === drawn(ArrowDownOutline) ? 'down' : svg
    }
    const before = SETTINGS.newer_on_top
    try {
      for (const [newerOnTop, parent, child] of [
        [true, 'down', 'up'],
        [false, 'up', 'down'],
      ] as const) {
        SETTINGS.newer_on_top = newerOnTop
        await open()
        await select(OLENA)
        await click(toggle())
        expect([arrow('Parent'), arrow('Child')]).toEqual([parent, child])
        wrapper!.unmount()
        wrapper = null
      }
    } finally {
      SETTINGS.newer_on_top = before
    }
  })

  it('shows a viewer no edit action in either mode', async () => {
    signInAs('viewer')
    await open()
    await select(OLENA)
    expect(editActions()).toEqual([])
    await click(toggle())
    expect(chip('No parents')).toBeDefined()
    expect(editActions()).toEqual([])
    expect(ghostsFor()).toEqual([])
  })

  it('counts the living who need a photo, and the chip filters them', async () => {
    // The server's Photo gap: Olena has none, Yakiv only an old one, Petro only undated ones.
    const photo: Record<string, 'none' | 'old' | 'undated'> = {
      [OLENA]: 'none',
      [YAKIV]: 'old',
      [idOf('Petro')]: 'undated',
    }
    served = {
      ...ARCHIVE,
      people: ARCHIVE.people.map((p) =>
        photo[p.id] ? withKind({ ...p, photo: photo[p.id]! }, 'photo') : p,
      ),
    }
    await open()
    await click(toggle())
    expect(chips()).toContain('Photo 3')
    // Petro was complete: the photo is his one gap now.
    expect(badge(idOf('Petro'))).toBe('1')
    expect(cardOf(idOf('Petro')).getAttribute('aria-label')).toContain(
      '1 research suggestion: add a photo',
    )
    expect(badge(OLENA)).toBe('3')

    await click(chip('Photo'))
    expect(lit()).toEqual(['Olena', 'Petro', 'Yakiv'])

    await select(YAKIV)
    expect(suggestionTitles()).toContain('Add a recent photo')
    await select(idOf('Petro'))
    expect(suggestionTitles()).toEqual(['Date a photo or add a recent one'])
    await select(OLENA)
    expect(suggestionTitles()).toContain('Add a photo')
    // The photos are on the person page: the suggestion opens it there.
    await click(button('Add photo')!)
    expect(router.currentRoute.value.path).toBe(`/people/${OLENA}`)
    expect(router.currentRoute.value.query).toEqual({ suggest: 'photo' })
  })

  // Misaka 19468: the badge counts every suggestion, so «Not needed» must take one off it.
  it('takes a suggestion answered Not needed off the panel, the card and the chips', async () => {
    let answered = false
    const olena = ARCHIVE.people.find((p) => p.id === OLENA)!
    const tree = (): Tree => ({
      ...ARCHIVE,
      people: ARCHIVE.people.map((p) => (p.id === OLENA && !answered ? withKind(p, 'surname') : p)),
    })
    served = tree()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
      if (url.pathname === `/api/people/${OLENA}/not-needed`) {
        expect(JSON.parse(String(init?.body))).toEqual({ kind: 'surname' })
        answered = true
        served = tree()
        return Response.json(record(OLENA))
      }
      return reply(input, init)
    })
    await open()
    await click(toggle())
    expect(badge(OLENA)).toBe('3')
    expect(chips()).toContain('Names 1')
    await select(OLENA)
    expect(suggestionTitles()).toContain('Add the surname')

    await click(button('Not needed')!)
    expect(calls(`/api/people/${OLENA}/not-needed`, 'POST')).toHaveLength(1)
    expect(suggestionTitles()).not.toContain('Add the surname')
    expect(badge(OLENA)).toBe(String(olena.suggestions.length))
    expect(chips().some((label) => label.startsWith('Names'))).toBe(false)
  })

  it('counts and filters by the other suggestions too: death, duplicates, names, sex', async () => {
    const kinds: Record<string, SuggestionKind[]> = {
      [OLENA]: ['sex', 'patronymic'],
      [YAKIV]: ['duplicate', 'death'],
      [idOf('Petro')]: ['surname'],
    }
    served = {
      ...ARCHIVE,
      people: ARCHIVE.people.map((p) =>
        (kinds[p.id] ?? []).reduce((person, kind) => withKind(person, kind), p),
      ),
    }
    await open()
    await click(toggle())
    expect(chips()).toEqual([
      'No parents 8',
      'One parent missing 2',
      'No birth date 4',
      'No death date 1',
      'Unsourced 14',
      'Conflicts 1',
      'Duplicates 1',
      'Names 2',
      'Sex unknown 1',
    ])
    await click(chip('Names'))
    expect(lit()).toEqual(['Olena', 'Petro'])
    await click(chip('Duplicates'))
    expect(lit()).toEqual(['Yakiv'])
    await click(chip('Sex unknown'))
    expect(lit()).toEqual(['Olena'])
    // Petro was complete: one suggestion, on his card too.
    expect(badge(idOf('Petro'))).toBe('1')
  })
})
