import type { Person, PersonEvent } from '../api/contracts'
import { livingText } from './living'
import { conflictTexts, count } from './people'
import { placeSettlement } from './places'
import { hasBirthDate } from './research'

/** What a suggestion opens: the event sheet (new, or an existing event's edit sheet with
 * its sources), the add-relative sheet, the edit sheet or the competing records. */
type SuggestionAction =
  /** A new event of this type, or the existing one (`eventId`) that has no date yet. */
  | { kind: 'event'; type: 'birth' | 'death'; eventId?: string }
  | { kind: 'source'; eventId: string }
  | { kind: 'parents'; sex: 'male' | 'female' | null }
  /** The edit sheet; `prefill` puts a suggested value in the shown name's empty field. */
  | { kind: 'edit'; prefill?: { patronymic?: string; surname?: string } }
  | { kind: 'claims' }
  /** The events on the timeline, to open one by one. */
  | { kind: 'timeline' }
  /** The person's photos; `upload`: straight to adding one. */
  | { kind: 'photos'; upload: boolean }
  /** The merge comparison with another record that may be the same person. */
  | { kind: 'duplicate'; personId: string }
  /** Saves this sex on the record at once (one tap; the person update). */
  | { kind: 'sex'; sex: 'male' | 'female' }

export interface Suggestion {
  key: string
  title: string
  text: string
  button: string
  action: SuggestionAction
  /** A second answer that hides the suggestion for good ("Not a duplicate"). */
  dismiss?: string
  /** Another action of the same weight under the first ("Male" under "Female"). */
  second?: { button: string; action: SuggestionAction }
}

export interface MissingParents {
  father: boolean
  mother: boolean
}

/** Which parents the record lacks: the server's own count (`missing_parents`, the rule behind
 * the tree's `missing_parents` and the research counters), so the page, the tree panel and the
 * counters agree even when an unlinked birth parent left an empty slot beside an adoptive,
 * foster or unknown one. "Add father/mother" then fills that family's slot. */
export function missingParentsOf(person: Pick<Person, 'missing_parents'>): MissingParents {
  const { father, mother } = person.missing_parents
  return { father, mother }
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
  // Within a kind, the server's order (the person's events in a life's frame).
  return vitals.sort((a, b) => VITALS.indexOf(a.type) - VITALS.indexOf(b.type))
}

function recorded(event: PersonEvent & { type: Vital }): string {
  const what = [event.date?.display, placeSettlement(event.place, event.place_text)]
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
  // Another record that may be this person (the server's check; "Not a duplicate" hides it).
  for (const other of person.possible_duplicates ?? []) {
    const born = other.birth_year === null ? '' : ` (b. ${other.birth_year})`
    items.push({
      key: `duplicate-${other.id}`,
      title: `Possible duplicate: ${other.display_name}${born}`,
      text:
        other.reason === 'years'
          ? 'The same name in another record, born within two years. Compare the two and merge them if they are one person.'
          : 'The same name and the same parents in another record. Compare the two and merge them if they are one person.',
      button: 'Compare',
      action: { kind: 'duplicate', personId: other.id },
      dismiss: 'Not a duplicate',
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
  if (person.photo === 'none' || person.photo === 'old') {
    const none = person.photo === 'none'
    items.push({
      key: 'photo',
      title: none ? 'Add a photo' : 'Add a recent photo',
      text: none
        ? 'No photo of them yet.'
        : 'The newest dated photo is more than 10 years old (5 for under-18s).',
      button: 'Add photo',
      action: { kind: 'photos', upload: true },
    })
  } else if (person.photo === 'undated') {
    items.push({
      key: 'photo',
      title: 'Date a photo or add a recent one',
      text: 'None of their photos has a date, so how recent they are is unknown.',
      button: 'Show photos',
      action: { kind: 'photos', upload: false },
    })
  }
  // Nothing is set by the patronymic: the one it tells is offered first, and says why.
  if (person.sex === 'unknown') {
    const hint = person.sex_hint ?? null
    const male = { button: 'Male', action: { kind: 'sex', sex: 'male' } } as const
    const female = { button: 'Female', action: { kind: 'sex', sex: 'female' } } as const
    const [first, second] = hint?.sex === 'female' ? [female, male] : [male, female]
    items.push({
      key: 'sex',
      title: 'Set sex',
      text: hint
        ? `${hint.sex === 'female' ? 'Female' : 'Male'} · from the patronymic ${hint.patronymic}.`
        : 'Sex unknown. Relation names (son or daughter) and name forms go by it.',
      button: first.button,
      action: first.action,
      second,
    })
  }
  // From the birth father by the archive's name forms (Settings → Name forms). A record
  // read from a server before name forms has none.
  const hinted: Partial<Person['name_suggestions']> = person.name_suggestions ?? {}
  if (hinted.patronymic) {
    items.push({
      key: 'patronymic',
      title: `Add patronymic: ${hinted.patronymic}`,
      text: 'From the father’s given name, by the name forms. It goes in once you save the name.',
      button: 'Add patronymic',
      action: { kind: 'edit', prefill: { patronymic: hinted.patronymic } },
    })
  }
  if (hinted.surname) {
    items.push({
      key: 'surname',
      title: `Add surname: ${hinted.surname}`,
      text: 'The father’s surname, by the name forms. It goes in once you save the name.',
      button: 'Add surname',
      action: { kind: 'edit', prefill: { surname: hinted.surname } },
    })
  } else if (!person.surname) {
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
