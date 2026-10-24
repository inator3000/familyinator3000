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

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import PersonView from '../../src/views/people/PersonView.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import {
  citation,
  dateOf,
  personEvent,
  personName,
  personRecord,
  personSource,
  sourceRef,
  summary,
} from '../support/proofFixtures'

const S1 = sourceRef(1, 'Metric book, Transfiguration Church, births 1921', 'church_record')
const S2 = sourceRef(2, 'Military registration card, 1945', 'military_record')
const S3 = sourceRef(3, 'Marriage certificate, Lubny 1947', 'civil_record')

let record: Person
let wrapper: ReturnType<typeof mount> | null = null

function respond(input: unknown): Response {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/tree') return Response.json({ ...mykolaTree, focus_id: record.id })
  if (url.pathname === '/api/me/home-person') return Response.json({ person: null })
  if (url.pathname === `/api/people/${record.id}`) return Response.json(record)
  return Response.json({ detail: 'not here' }, { status: 404 })
}

async function open(person: Person) {
  record = person
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/person/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(`/person/${person.id}`)
  wrapper = mount(
    { template: '<router-view />' },
    {
      global: { plugins: [router] },
      attachTo: document.body,
    },
  )
  await flushPromises()
  return router
}

const card = (title: string): HTMLElement => {
  const found = [...document.body.querySelectorAll<HTMLElement>('.inator-page-card')].find(
    (element) => element.querySelector('.inator-section-header__title')?.textContent === title,
  )
  if (!found) throw new Error(`no ${title} card`)
  return found
}
const badges = (root: Element) =>
  [...root.querySelectorAll('.fam-source-badge')].map((badge) => badge.textContent?.trim())
const text = (root: Element) => (root.textContent ?? '').replace(/\s+/g, ' ')

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => respond(input))
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('proof on the person page', () => {
  it('gives every event its state and one badge per distinct source, in order', async () => {
    const baptism = personEvent({
      type: 'baptism',
      date: dateOf(1921, 'May 1921'),
      citations: [citation(S2), citation(S1), citation(S2, { page: 'ark. 46' })],
    })
    const residence = personEvent({ type: 'residence', date: dateOf(1946) })
    await open(personRecord({ events: [baptism, residence] }))

    const items = [...card('Events').querySelectorAll('.timeline__item')]
    expect(items.map((item) => item.className)).toEqual([
      'timeline__item timeline__item--confirmed',
      'timeline__item timeline__item--unconfirmed',
    ])
    expect(badges(items[0]!)).toEqual(['S2', 'S1'])
    expect(items[0]!.querySelector('a.fam-source-badge')?.getAttribute('href')).toBe(
      `/sources/${S2.id}`,
    )
    expect(text(items[0]!)).not.toContain('No source')
    // The unsourced one has no badge, a quiet chip instead.
    expect(badges(items[1]!)).toEqual([])
    expect(items[1]!.querySelector('.inator-tone-chip')?.textContent?.trim()).toBe('No source')
  })

  it('shows each competing record with its sources beside "also recorded"', async () => {
    const born1921 = personEvent({
      type: 'birth',
      date: dateOf(1921, '14 May 1921'),
      proof: 'conflicting',
      citations: [citation(S1)],
    })
    const born1923 = personEvent({
      type: 'birth',
      date: dateOf(1923),
      preferred: false,
      proof: 'conflicting',
      citations: [citation(S2)],
      note: 'Military card',
    })
    await open(personRecord({ conflicts: ['birth'], events: [born1921, born1923] }))

    const events = card('Events')
    expect(events.querySelectorAll('.timeline__item')).toHaveLength(1)
    const sides = [...events.querySelectorAll('.timeline__side')].map((side) => text(side).trim())
    expect(sides).toEqual(['14 May 1921 S1', '1923 S2'])
    expect(events.querySelectorAll('.timeline__vs')).toHaveLength(1)
    expect(text(events)).toContain('Also recorded 1923 · Military card')
    expect(events.querySelector('.timeline__item--conflicting')).not.toBeNull()
  })

  it('counts the facts on the page by state in the header', async () => {
    const names = [
      personName({ citations: [citation(S1)] }),
      personName({ display: 'Николай Петровичъ Коваленко', script: 'cyrillic', type: 'religious' }),
    ]
    const events = [
      personEvent({ type: 'birth', citations: [citation(S1)] }),
      personEvent({ type: 'death', citations: [citation(S3)] }),
      personEvent({ type: 'residence' }),
    ]
    await open(personRecord({ names, events }))

    const chips = [...document.body.querySelectorAll('.person-head__chips .inator-tone-chip')]
    const words = chips.map((chip) => chip.textContent?.trim())
    expect(words).toContain('3 facts confirmed')
    expect(words).toContain('2 without a source')
    // The name in records carries its own mark: no source yet.
    const other = document.body.querySelector('.person-head__other')!
    expect(other.querySelector('[aria-label="Name: no source"]')).not.toBeNull()
  })

  it('leaves a godparent part out of the counts, the hint and the No source chip', async () => {
    const names = [personName({ citations: [citation(S1)] })]
    const events = [
      personEvent({ type: 'birth', citations: [citation(S1)] }),
      personEvent({ type: 'baptism', role: 'godparent' }),
      personEvent({ type: 'marriage', role: 'godparent', citations: [citation(S3)] }),
    ]
    await open(personRecord({ names, events }))

    const chips = [...document.body.querySelectorAll('.person-head__chips .inator-tone-chip')]
    const words = chips.map((chip) => chip.textContent?.trim())
    // The birth and the name: the godparent's baptism and marriage are other people's facts.
    expect(words).toContain('2 facts confirmed')
    expect(words.some((word) => word?.includes('without a source'))).toBe(false)
    const timeline = card('Events')
    expect(timeline.querySelectorAll('.timeline__item')).toHaveLength(3)
    expect(text(timeline.querySelector('.inator-section-header')!)).not.toContain('unsourced')
    expect(timeline.querySelector('.timeline__note')).toBeNull()
  })

  it('lists the sources in the order the API gives, with what each supports', async () => {
    const sources = [
      personSource(S3, ['Marriage · 12 Oct 1947']),
      personSource(S1, ['Birth · 14 May 1921', 'Baptism', 'Name']),
    ]
    const router = await open(personRecord({ sources }))

    const rows = [...card('Sources').querySelectorAll('.inator-interactive-row')]
    expect(rows.map((row) => badges(row)[0])).toEqual(['S3', 'S1'])
    expect(text(rows[1]!)).toContain('Birth · 14 May 1921, Baptism, Name')
    // The row is the link to the source; its badge is no second link inside it.
    expect([...rows[0]!.querySelectorAll('a')].map((link) => link.className)).toEqual([
      'inator-interactive-row__main',
    ])
    rows[0]!.querySelector<HTMLAnchorElement>('.inator-interactive-row__main')!.click()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe(`/sources/${S3.id}`)
  })

  it('says so when no source is cited yet', async () => {
    await open(personRecord())
    expect(text(card('Sources'))).toContain('No sources yet.')
  })

  it('shows the evidence for the link to the parents', async () => {
    const parents = [
      {
        family_id: 'f0',
        kind: 'married',
        parents: [{ person: summary(), relation: 'birth' }],
        citations: [citation(S1)],
      },
    ] as unknown as Person['relatives']['parents']
    await open(
      personRecord({ relatives: { step_parents: [], parents, families: [], siblings: [] } }),
    )
    const evidence = card('Relatives').querySelector('.person-rel__evidence')!
    expect(text(evidence).trim()).toBe('Evidence S1')
  })

  it('opens the edit sheet of the unsourced birth from "Find a source for the birth"', async () => {
    const birth = personEvent({ type: 'birth', date: dateOf(1921, '14 May 1921') })
    await open(
      personRecord({
        events: [birth],
        birth: { event_id: birth.id, date: birth.date, place_text: null },
        suggestions: [
          { key: `source-${birth.id}`, kind: 'source', event_id: birth.id, event_type: 'birth' },
        ],
      }),
    )
    const row = [...card('Research suggestions').querySelectorAll('.inator-interactive-row')].find(
      (element) => text(element).includes('Find a source for the birth'),
    )!
    row.querySelector<HTMLButtonElement>('.inator-interactive-row__trailing button')!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('Edit birth')
  })
})

describe('other names on the person page', () => {
  // A Cyrillic married name over a Cyrillic birth name: the birth name is labelled as such,
  // "other script" is only for a birth name in another script than the display name (18618).
  it('labels a birth name in the display name’s script "birth name"', async () => {
    const names = [
      personName({ type: 'married', script: 'cyrillic', display: 'Ніна Степанівна Гаврилюк' }),
      personName({ script: 'cyrillic', display: 'Ніна Степанівна Левчук' }),
    ]
    await open(personRecord({ names, display_script: 'cyrillic' }))
    const other = document.body.querySelector('.person-head__other')!
    expect(text(other)).toContain('Ніна Степанівна Левчук · birth name')
    expect(text(other)).not.toContain('other script')
  })

  it('labels a birth name in another script "other script"', async () => {
    const names = [
      personName({ display: 'Mykola Petrovych Kovalenko' }),
      personName({ script: 'cyrillic', display: 'Микола Петрович Коваленко' }),
    ]
    await open(personRecord({ names, display_script: 'latin' }))
    expect(text(document.body.querySelector('.person-head__other')!)).toContain(
      'Микола Петрович Коваленко · other script',
    )
  })
})
