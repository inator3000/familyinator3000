import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it } from 'vitest'
import type { PersonListItem, PlaceAt } from '../../src/api/contracts'
import PersonRow from '../../src/components/PersonRow.vue'
import { claimComparison } from '../../src/lib/proof'
import { suggestionsFor } from '../../src/lib/suggestions'
import { dateOf, personEvent, personRecord, summary } from '../support/proofFixtures'

// Misaka 19138: one-line lists show the settlement, not the street («вулиця тільки шум»);
// People shows the tree card's city (19155: «одне місце скрізь краще»).

/** A place as the server names it on a record's date: in full, and by its settlement. */
const at = (id: string, full: string, settlement: string): PlaceAt => ({
  id,
  type: 'building',
  name: full.split(', ')[0]!,
  name_today: full.split(', ')[0]!,
  name_then: full,
  name_now: full,
  settlement,
})

describe('a People row', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function line(person: PersonListItem) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
    })
    await router.push('/people')
    wrapper = mount(PersonRow, { props: { person }, global: { plugins: [router] } })
    return wrapper.text()
  }

  it('shows the tree card’s city: where they lived beats where they were born', async () => {
    const person = {
      ...summary({ id: 'p1', display_name: 'Надія Тестенко', lifespan: '1938–2001' }),
      birth: {
        event_id: 'b1',
        date: dateOf(1938),
        place: at('s1', 'вул. Садова, 12, Красносілля, Лубенський р-н', 'Красносілля'),
        place_text: null,
      },
      city: { name: 'Олександрівка, Донецька обл.', place_id: 'v2', source: 'residence' },
    } as PersonListItem
    const text = await line(person)
    expect(text).toContain('1938–2001 · Олександрівка, Донецька обл.')
    expect(text).not.toContain('Садова')
    expect(text).not.toContain('Красносілля')
  })
})

describe('Research suggestions', () => {
  it('name the village of a marriage in its church', () => {
    const marriage = personEvent({
      type: 'marriage',
      family: { id: 'f1', partner_id: 'h', partner_name: 'Ганна Шевчук' },
      date: dateOf(1947, '12 Oct 1947'),
      place: at('c1', 'Свято-Покровська церква, Зелена Долина, Лубенський р-н', 'Зелена Долина'),
    })
    const source = { key: `source-${marriage.id}`, kind: 'source', event_id: marriage.id }
    const [item] = suggestionsFor(
      personRecord({ events: [marriage], suggestions: [{ ...source, event_type: 'marriage' }] }),
    )
    expect(item!.text).toContain('(12 Oct 1947, Зелена Долина)')
    expect(item!.text).not.toContain('церква')
  })
})

describe('claim chips that tell competing records apart by place', () => {
  const birth = (place: PlaceAt) => personEvent({ type: 'birth', date: dateOf(1921), place })

  it('show the settlements', () => {
    const claims = [
      birth(at('s1', 'вул. Миру, 3, Олександрівка, Донецька обл.', 'Олександрівка, Донецька обл.')),
      birth(at('s2', 'вул. Садова, 12, Красносілля', 'Красносілля')),
    ]
    expect(claimComparison(claims).map((chip) => chip.text)).toEqual([
      'Олександрівка, Донецька обл.',
      'Красносілля',
    ])
  })

  it('keep the places’ own names when both lie in one settlement', () => {
    const claims = [
      birth(at('c1', 'Свято-Покровська церква, Красносілля', 'Красносілля')),
      birth(at('c2', 'Миколаївська церква, Красносілля', 'Красносілля')),
    ]
    expect(claimComparison(claims).map((chip) => chip.text)).toEqual([
      'Свято-Покровська церква',
      'Миколаївська церква',
    ])
  })
})
