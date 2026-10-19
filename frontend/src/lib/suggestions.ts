import type { Person, PersonEvent } from '../api/contracts'
import { livingText } from './living'
import { conflictTexts } from './people'
import { placeShort } from './places'

/** What a suggestion opens: the event sheet (new, or an existing event's edit sheet with
 * its sources), the add-relative sheet, the edit sheet or the competing records. */
type SuggestionAction =
  | { kind: 'event'; type: 'birth' | 'death' }
  | { kind: 'source'; eventId: string }
  | { kind: 'parents'; sex: 'male' | 'female' | null }
  | { kind: 'edit' }
  | { kind: 'claims' }

export interface Suggestion {
  key: string
  title: string
  text: string
  button: string
  action: SuggestionAction
}

export interface MissingParents {
  father: boolean
  mother: boolean
}

const VITALS = ['birth', 'marriage', 'death'] as const
type Vital = (typeof VITALS)[number]

/** The preferred birth, marriages (one per family) and death with no source yet. Conflicting
 * records are left out: choosing the preferred one comes first. */
function unsourcedVitals(person: Pick<Person, 'events'>): (PersonEvent & { type: Vital })[] {
  const vitals = person.events.filter(
    (event): event is PersonEvent & { type: Vital } =>
      (VITALS as readonly string[]).includes(event.type) &&
      event.preferred &&
      event.role === 'principal' &&
      event.proof === 'unconfirmed' &&
      (event.type === 'marriage' ? !!event.family : !event.family),
  )
  const key = (event: PersonEvent) => event.date?.sort_key ?? Number.MAX_SAFE_INTEGER
  return vitals.sort((a, b) => VITALS.indexOf(a.type) - VITALS.indexOf(b.type) || key(a) - key(b))
}

function recorded(event: PersonEvent & { type: Vital }): string {
  const what = [event.date?.display, placeShort(event.place, event.place_text)]
    .filter(Boolean)
    .join(', ')
  if (event.type === 'marriage') {
    const partner = event.family?.partner_name
    const head = partner ? `The marriage with ${partner}` : 'The marriage'
    return what ? `${head} (${what})` : head
  }
  return what ? `The ${event.type} (${what})` : `The ${event.type}`
}

/** Next steps for a sparse record, each one an action on this page. */
export function suggestionsFor(person: Person, missing: MissingParents): Suggestion[] {
  const items: Suggestion[] = []
  for (const [index, text] of conflictTexts(person).entries()) {
    items.push({
      key: `conflict-${person.conflicts[index]}`,
      title: 'Choose the preferred record',
      text: `${text}: the header, the tree and the lifespan follow the preferred one.`,
      button: 'Choose',
      action: { kind: 'claims' },
    })
  }
  for (const event of unsourcedVitals(person)) {
    items.push({
      key: `source-${event.id}`,
      title: `Find a source for the ${event.type}`,
      text: `${recorded(event)} has no source yet: cite a record, a certificate, a letter or an interview.`,
      button: 'Add source',
      action: { kind: 'source', eventId: event.id },
    })
  }
  if (!person.birth?.date) {
    items.push({
      key: 'birth',
      title: 'Add birth',
      text: 'No birth date yet. A year, "about" or "between" is enough.',
      button: 'Add birth',
      action: { kind: 'event', type: 'birth' },
    })
  }
  if (!person.living && !person.death) {
    const why =
      person.living_override === false ? 'Set as deceased' : livingText(person.living_derived)
    items.push({
      key: 'death',
      title: 'Add death',
      text: `${why}, but no death is recorded.`,
      button: 'Add death',
      action: { kind: 'event', type: 'death' },
    })
  }
  if (missing.father || missing.mother) {
    const both = missing.father && missing.mother
    items.push({
      key: 'parents',
      title: both ? 'Add parents' : missing.father ? 'Add father' : 'Add mother',
      text: both ? 'Parents unknown.' : `Only one birth parent is known.`,
      button: both ? 'Add parent' : missing.father ? 'Add father' : 'Add mother',
      action: { kind: 'parents', sex: both ? null : missing.father ? 'male' : 'female' },
    })
  }
  if (!person.surname) {
    items.push({
      key: 'surname',
      title: 'Add the surname',
      text: 'Surname unknown. A birth or married surname can go in as its own name.',
      button: 'Edit names',
      action: { kind: 'edit' },
    })
  }
  return items
}
