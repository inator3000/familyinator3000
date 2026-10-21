import type { Person, PersonEvent, Sex } from '../api/contracts'
import { livingText } from './living'
import { conflictTexts, count } from './people'
import { placeShort } from './places'
import { hasBirthDate } from './research'

/** What a suggestion opens: the event sheet (new, or an existing event's edit sheet with
 * its sources), the add-relative sheet, the edit sheet or the competing records. */
type SuggestionAction =
  /** A new event of this type, or the existing one (`eventId`) that has no date yet. */
  | { kind: 'event'; type: 'birth' | 'death'; eventId?: string }
  | { kind: 'source'; eventId: string }
  | { kind: 'parents'; sex: 'male' | 'female' | null }
  | { kind: 'edit' }
  | { kind: 'claims' }
  /** The events on the timeline, to open one by one. */
  | { kind: 'timeline' }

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

/** Which parents the record lacks, as the server counts them (`missing_parents`): the first
 * family the person is a birth child of, by either parent, short of two partners. */
export function missingParentsOf(person: Pick<Person, 'relatives'>): MissingParents {
  const birth = person.relatives.parents.find((family) =>
    family.parents.some((parent) => parent.relation === 'birth'),
  )
  const parents = birth?.parents ?? []
  if (parents.length >= 2) return { father: false, mother: false }
  const has = (sex: Sex) => parents.some((parent) => parent.person.sex === sex)
  const unknownSex = parents.some(
    (parent) => parent.person.sex !== 'male' && parent.person.sex !== 'female',
  )
  return {
    father: !has('male') && !(unknownSex && has('female')),
    mother: !has('female') && !(unknownSex && has('male')),
  }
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
  const vitals = unsourcedVitals(person)
  for (const event of vitals) {
    items.push({
      key: `source-${event.id}`,
      title: `Find a source for the ${event.type}`,
      text: `${recorded(event)} has no source yet: cite a record, a certificate, a letter or an interview.`,
      button: 'Add source',
      action: { kind: 'source', eventId: event.id },
    })
  }
  // The rest of what the Dashboard counts as without a source: other events and the names.
  const others = person.unsourced_events - vitals.length
  if (others > 0) {
    items.push({
      key: 'events-source',
      title:
        others === 1
          ? 'Find a source for one more event'
          : `Find sources for ${others} more events`,
      text: `${count(others, 'other event', 'other events')} on the timeline ${others === 1 ? 'has' : 'have'} no source yet.`,
      button: 'Show events',
      action: { kind: 'timeline' },
    })
  }
  const names = person.unsourced_names
  if (names > 0) {
    items.push({
      key: 'names-source',
      title: names === 1 ? 'Find a source for a name' : `Find sources for ${names} names`,
      text: `${count(names, 'name', 'names')} without a source yet: cite the record or the document it is written in.`,
      button: 'Edit names',
      action: { kind: 'edit' },
    })
  }
  if (!hasBirthDate(person)) {
    // A birth with a phrase alone opens that event for its date.
    const eventId = person.birth?.event_id
    items.push({
      key: 'birth',
      title: 'Add birth',
      text: 'No birth date yet. A year, "about" or "between" is enough.',
      button: 'Add birth',
      action: eventId
        ? { kind: 'event', type: 'birth', eventId }
        : { kind: 'event', type: 'birth' },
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
