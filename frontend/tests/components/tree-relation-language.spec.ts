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

import type { Tree, TreePath } from '../../src/api/contracts'
import { setTokensFromResponse } from '../../src/api/client'
import TreeView from '../../src/views/tree/TreeView.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// The View's "Relation names" switch (Misaka 18969 item 6): the server names relatives in the
// saved language, and the cards, the panel, the path and the export show its words.

const id = (given: string, generation: number) =>
  mykola.people.find((p) => p.given === given && p.generation === generation)!.id
const ANDRII = id('Andrii', 2)
const PETRO = id('Petro', 1)
const MYKOLA = id('Mykola', 0)
const OLD_PETRO = id('Petro', -1)
const HRYHORII = id('Hryhorii', -2)
const familyOf = (child: string) =>
  mykola.families.find((f) => f.children.some((c) => c.person_id === child))!.id

/** What the server answers from the Home person Andrii, by language. */
const NAMES: Record<string, Record<string, string>> = {
  en: { [PETRO]: 'father', [MYKOLA]: 'grandfather', [HRYHORII]: 'great-great-grandfather' },
  uk: { [PETRO]: 'батько', [MYKOLA]: 'дід', [HRYHORII]: 'прапрадід' },
}
const COEFFICIENT: Record<string, string> = { [PETRO]: '1/2', [MYKOLA]: '1/4', [HRYHORII]: '1/16' }
/** The server names in the request's language, else the saved one. */
const kinship = (personId: string, language: string) => {
  const name = NAMES[language]![personId]
  return name ? { name, coefficient: COEFFICIENT[personId]!, blood: true } : null
}
function tree(language: string): Tree {
  return {
    ...mykola,
    mode: 'blood',
    up: null,
    down: null,
    total: mykola.people.length,
    // The tree is centred on the Home person, whom every relation is counted from.
    focus_id: ANDRII,
    home_id: ANDRII,
    anchor_id: ANDRII,
    people: mykola.people.map((person) => ({
      ...person,
      city: null,
      kinship: kinship(person.id, language),
    })),
  } as unknown as Tree
}
const climb = [ANDRII, PETRO, MYKOLA, OLD_PETRO, HRYHORII]
const path = (language: string): TreePath => ({
  kinship: kinship(HRYHORII, language),
  people: climb,
  links: climb.slice(1).map((to, i) => ({
    from_id: climb[i]!,
    to_id: to,
    kind: 'parent' as const,
    family_id: familyOf(climb[i]!),
  })),
  turn_partners: [],
})

const summary = (given: string, generation: number) =>
  mykola.people.find((p) => p.given === given && p.generation === generation)!
/** Mykola's record as the server sends it: each relative with the English row's data and the
 * Ukrainian name (the backend namer's words, `role_uk`; a step row's link, `link_uk`). */
const MYKOLAS_RELATIVES = {
  parents: [
    {
      family_id: familyOf(MYKOLA),
      kind: 'married',
      parents: [{ person: summary('Petro', -1), relation: 'birth', role_uk: 'батько' }],
      citations: [],
    },
  ],
  step_parents: [
    {
      person: summary('Lidiia', 0),
      parent: summary('Petro', -1),
      family_id: 'lidiia',
      kind: 'married',
      ended: false,
      role_uk: 'мачуха',
      link_uk: 'дружина батька',
    },
  ],
  families: [
    {
      family_id: familyOf(PETRO),
      kind: 'married',
      partner: summary('Hanna', 0),
      partner_role_uk: 'дружина',
      marriage: { event_id: 'm', date: { display: '1947' }, place: null, place_text: null },
      divorce: null,
      ended: false,
      children: [
        {
          person: summary('Petro', 1),
          relation: 'birth',
          other_relation: 'birth',
          position: 0,
          citations: [],
          role_uk: 'син',
        },
      ],
      stepchildren: [],
      citations: [],
    },
  ],
  siblings: [
    {
      person: summary('Stepan', -1),
      kind: 'half',
      family_id: 'lidiia',
      through: [summary('Petro', -1)],
      role_uk: 'єдинокровний брат',
    },
  ],
}

const SETTINGS = {
  mode: 'blood',
  newer_on_top: true,
  family_sides: false,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic', 'relation', 'distance'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: false,
  generation_labels: false,
  relation_language: 'en',
}
let stored: Record<string, unknown>
/** A PATCH waits for this while it is set: a save still in flight. */
let held: Promise<void> | null = null
/** Reads in Ukrainian wait for this while it is set: answers still loading. */
let ukReads: Promise<void> | null = null

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const url = new URL(String(input instanceof Request ? input.url : input), 'https://x.test')
  const method = ((input instanceof Request ? input.method : init?.method) ?? 'GET').toUpperCase()
  if (url.pathname === '/api/me/tree-settings') {
    if (method === 'PATCH') {
      if (held) await held
      stored = { ...stored, ...JSON.parse(String(init?.body)) }
    }
    return Response.json(stored)
  }
  const language = url.searchParams.get('relation_language') ?? (stored.relation_language as string)
  if (language === 'uk' && ukReads && url.pathname.startsWith('/api/tree')) await ukReads
  if (url.pathname === '/api/tree') return Response.json(tree(language))
  if (url.pathname === '/api/tree/path') return Response.json(path(language))
  const person = url.pathname.match(/^\/api\/people\/([0-9a-f-]{36})$/)?.[1]
  if (person) {
    const p = mykola.people.find((entry) => entry.id === person)!
    return Response.json({
      ...p,
      events: [],
      conflicts: [],
      relatives:
        person === MYKOLA
          ? MYKOLAS_RELATIVES
          : { step_parents: [], parents: [], families: [], siblings: [] },
      media: [],
      places: [],
      sources: [],
    })
  }
  return Response.json({ detail: 'not here' }, { status: 404 })
}

const cardOf = (personId: string) => {
  const p = mykola.people.find((entry) => entry.id === personId)!
  return [
    ...document.body.querySelectorAll<HTMLElement>('button.fam-node:not(.fam-node--ref)'),
  ].find((card) => card.getAttribute('aria-label')?.startsWith(`${p.display_name}, ${p.lifespan}`))!
}
const kinLine = (personId: string) =>
  cardOf(personId).querySelector('.fam-node__kin')?.textContent?.trim() ?? null
const panelLine = () => document.body.querySelector('.fam-panel__kin')?.textContent?.trim() ?? null
/** The panel's relation line, which shows the path: found by what its name says it does. */
const showPath = () =>
  [...document.body.querySelectorAll<HTMLElement>('.fam-panel button')].find((b) =>
    b.getAttribute('aria-label')?.endsWith(', show path'),
  )
const banner = () =>
  document.body.querySelector('[role="status"].tree-path-banner')?.textContent?.trim()
const chain = () =>
  [...document.body.querySelectorAll('.fam-path__chain .fam-path__step')]
    .map((step) => step.textContent!.replace('→', '').replace(/\s+/g, ' ').trim())
    .join(' → ')
const button = (text: string) =>
  [...document.body.querySelectorAll<HTMLElement>('button')].find(
    (b) => b.textContent?.trim() === text,
  )
const radio = (label: string) =>
  [...document.body.querySelectorAll<HTMLElement>('[role="radio"]')].find(
    (item) => item.textContent?.trim() === label,
  )

describe('the relation names switch', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let saved: Blob[]

  beforeEach(() => {
    document.body.innerHTML = ''
    stored = { ...SETTINGS }
    held = null
    ukReads = null
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    saved = []
    vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
      saved.push(blob as Blob)
      return `blob:export-${saved.length}`
    })
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/tree', component: TreeView },
        { path: '/', component: { template: '<p>dashboard</p>' } },
      ],
    })
    await router.push(`/tree?focus=${ANDRII}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router], stubs: { transition: false } }, attachTo: document.body },
    )
    await flushPromises()
  }
  async function showHryhoriisPath() {
    cardOf(HRYHORII).dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    showPath()!.click()
    await flushPromises()
  }
  async function exported(): Promise<string> {
    document.body.querySelector<HTMLElement>('button[aria-label="Export image"]')!.click()
    await vi.waitFor(() => expect(button('Export')).toBeTruthy())
    button('Export')!.click()
    await vi.waitFor(() => expect(saved).toHaveLength(1))
    return saved[0]!.text()
  }

  it('saves Українська from View, and the cards, the panel and the path follow', async () => {
    await open()
    await showHryhoriisPath()
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather · 1/16')
    expect(panelLine()).toBe('Your great-great-grandfather · 1/16')
    expect(banner()).toBe('Hryhorii is your great-great-grandfather · 1/16')

    button('View')!.click()
    await flushPromises()
    expect(radio('English')!.getAttribute('aria-checked')).toBe('true')
    radio('Українська')!.click()
    await flushPromises()
    expect(stored.relation_language).toBe('uk')

    expect(kinLine(HRYHORII)).toBe('прапрадід · 1/16')
    expect(kinLine(MYKOLA)).toBe('дід · 1/4')
    expect(panelLine()).toBe('Прапрадід · 1/16')
    // The line stays the path's toggle in the other language, pressed while the path is drawn.
    const line = document.body.querySelector('.fam-panel__kin')!
    expect(line.getAttribute('aria-label')).toBe('Прапрадід · 1/16, show path')
    expect(line.getAttribute('aria-pressed')).toBe('true')
    expect(line.getAttribute('title')).toBe('Прапрадід · 1/16, hide path')
    // A label starts with a capital in either language; the cards' lines and the chain's
    // words in brackets stay lower case, as in English.
    expect(banner()).toBe('Hryhorii: Прапрадід · 1/16')
    expect(chain()).toBe(
      'You → Petro (батько) → Mykola (дід) → Petro (прадід) → Hryhorii (прапрадід)',
    )
    // And back.
    radio('English')!.click()
    await flushPromises()
    expect(stored.relation_language).toBe('en')
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather · 1/16')
    expect(chain()).toBe(
      'You → Petro (father) → Mykola (grandfather) → Petro (great-grandfather) → ' +
        'Hryhorii (great-great-grandfather)',
    )
  })

  it('names the panel’s Relatives in the chosen language, the rest of the panel in English', async () => {
    // Misaka 19073: "Relation names в Relatives (person card on tree) залишились на англійській".
    const rows = () =>
      [...document.body.querySelectorAll('.fam-panel__rows .fam-row-sub')].map((row) =>
        row
          .textContent!.replace(/\s+/g, ' ')
          .trim()
          .replace(/ · [^·]*$/, ''),
      )
    await open()
    cardOf(MYKOLA).dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    const english = [
      'Father',
      'Stepmother · Petro’s wife',
      'Wife · m. 1947',
      'Son',
      'Half-brother · via Petro',
    ]
    expect(rows().map((row) => row.replace("'", '’'))).toEqual(english)

    button('View')!.click()
    await flushPromises()
    radio('Українська')!.click()
    await flushPromises()
    expect(rows()).toEqual([
      'Батько',
      'Мачуха · дружина батька',
      'Дружина · m. 1947',
      'Син',
      'Єдинокровний брат · via Petro',
    ])
    // Only the relation words: the section and its buttons stay English.
    const panel = document.body.querySelector('.fam-panel')!.textContent
    expect(panel).toContain('Relatives')
    expect(panel).toContain('Open profile')

    radio('English')!.click()
    await flushPromises()
    expect(rows().map((row) => row.replace("'", '’'))).toEqual(english)
  })

  it('asks for the shown language, so a path opened while the save is in flight matches', async () => {
    await open()
    cardOf(HRYHORII).dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    let release = () => {}
    held = new Promise((resolve) => {
      release = resolve
    })
    button('View')!.click()
    await flushPromises()
    radio('Українська')!.click()
    await flushPromises()
    // The save has not landed when the path is asked for.
    expect(stored.relation_language).toBe('en')
    showPath()!.click()
    await flushPromises()
    release()
    await flushPromises()
    expect(stored.relation_language).toBe('uk')
    expect(kinLine(HRYHORII)).toBe('прапрадід · 1/16')
    expect(panelLine()).toBe('Прапрадід · 1/16')
    // A label starts with a capital in either language; the cards' lines and the chain's
    // words in brackets stay lower case, as in English.
    expect(banner()).toBe('Hryhorii: Прапрадід · 1/16')
    expect(chain()).toBe(
      'You → Petro (батько) → Mykola (дід) → Petro (прадід) → Hryhorii (прапрадід)',
    )
    const asked = mocks.fetcher.mock.calls
      .map(
        ([input]) =>
          new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
      )
      .filter((url) => url.pathname === '/api/tree/path')
    expect(asked.map((url) => url.searchParams.get('relation_language'))).toEqual(['uk'])
  })

  it('ends in English when switched back while the Ukrainian answers are still loading', async () => {
    await open()
    await showHryhoriisPath()
    let release = () => {}
    ukReads = new Promise((resolve) => {
      release = resolve
    })
    button('View')!.click()
    await flushPromises()
    radio('Українська')!.click()
    await flushPromises()
    radio('English')!.click()
    await flushPromises()
    release()
    await flushPromises()
    expect(stored.relation_language).toBe('en')
    expect(kinLine(HRYHORII)).toBe('great-great-grandfather · 1/16')
    expect(panelLine()).toBe('Your great-great-grandfather · 1/16')
    expect(banner()).toBe('Hryhorii is your great-great-grandfather · 1/16')
    expect(chain()).toBe(
      'You → Petro (father) → Mykola (grandfather) → Petro (great-grandfather) → ' +
        'Hryhorii (great-great-grandfather)',
    )
  })

  it('offers the switch with the Relation line off: the panel and the path still use it', async () => {
    stored = { ...stored, card_fields: ['patronymic'], relation_language: 'uk' }
    await open()
    expect(cardOf(HRYHORII).querySelector('.fam-node__kin')).toBeNull()
    await showHryhoriisPath()
    expect(panelLine()).toBe('Прапрадід · 1/16')
    expect(chain()).toBe(
      'You → Petro (батько) → Mykola (дід) → Petro (прадід) → Hryhorii (прапрадід)',
    )
    button('View')!.click()
    await flushPromises()
    expect(radio('Українська')!.getAttribute('aria-checked')).toBe('true')
  })

  it('exports the cards with the same words', async () => {
    stored = { ...stored, relation_language: 'uk' }
    await open()
    const svg = await exported()
    // The card's line, cut to the card's width as on screen.
    expect(svg).toMatch(/>прапрадід · 1\/(16|…)<\/text>/)
    expect(svg).not.toContain('great-great-grandfather')
  })
})
