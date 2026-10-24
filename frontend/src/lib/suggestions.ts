import { api } from '../api/client'
import type { Person, PersonEvent, ResearchItem, SuggestionKind } from '../api/contracts'
import { livingText } from './living'
import { conflictTexts, count } from './people'
import { placeSettlement } from './places'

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
  kind: SuggestionKind
  title: string
  text: string
  button: string
  action: SuggestionAction
  /** A second answer that hides the suggestion for good ("Not a duplicate", "Not needed"). */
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

type Vital = 'birth' | 'marriage' | 'death'

function recorded(event: PersonEvent | undefined, type: Vital): string {
  const what = event
    ? [event.date?.display, placeSettlement(event.place, event.place_text)]
        .filter(Boolean)
        .join(', ')
    : ''
  if (type === 'marriage') {
    const partner = event?.family?.partner_name
    const head = partner ? `The marriage with ${partner}` : 'The marriage'
    return what ? `${head} (${what})` : head
  }
  return what ? `The ${type} (${what})` : `The ${type}`
}

/** The second answer that hides a suggestion for good, by its kind. */
const DISMISS: Partial<Record<SuggestionKind, string>> = {
  duplicate: 'Not a duplicate',
  sex: 'Keep unknown',
  patronymic: 'Not needed',
  surname: 'Not needed',
}

/** One of the server's suggestions in words, with the action on this page. */
function present(person: Person, item: ResearchItem): Suggestion {
  const base = { key: item.key, kind: item.kind }
  const dismiss = DISMISS[item.kind]
  switch (item.kind) {
    case 'conflict': {
      const [text] = conflictTexts({ conflicts: [item.event_type ?? ''], events: person.events })
      return {
        ...base,
        title: 'Choose the preferred record',
        text: `${text}: the header, the tree and the lifespan follow the preferred one.`,
        button: 'Choose',
        action: { kind: 'claims' },
      }
    }
    case 'duplicate': {
      const other = item.duplicate!
      const born = other.birth_year === null ? '' : ` (b. ${other.birth_year})`
      return {
        ...base,
        title: `Possible duplicate: ${other.display_name}${born}`,
        text:
          other.reason === 'years'
            ? 'The same name in another record, born within two years. Compare the two and merge them if they are one person.'
            : 'The same name and the same parents in another record. Compare the two and merge them if they are one person.',
        button: 'Compare',
        action: { kind: 'duplicate', personId: other.id },
        dismiss,
      }
    }
    case 'source': {
      const eventId = item.event_id!
      const type = (item.event_type ?? 'birth') as Vital
      const event = person.events.find((found) => found.id === eventId)
      return {
        ...base,
        title: `Find a source for the ${type}`,
        text: `${recorded(event, type)} has no source yet: cite a record, a certificate, a letter or an interview.`,
        button: 'Add source',
        action: { kind: 'source', eventId },
      }
    }
    case 'events_source': {
      const others = item.count ?? 0
      return {
        ...base,
        title:
          others === 1
            ? 'Find a source for one more event'
            : `Find sources for ${others} more events`,
        text: `${count(others, 'other event', 'other events')} on the timeline ${others === 1 ? 'has' : 'have'} no source yet.`,
        button: 'Show events',
        action: { kind: 'timeline' },
      }
    }
    case 'names_source': {
      const names = item.count ?? 0
      return {
        ...base,
        title: names === 1 ? 'Find a source for a name' : `Find sources for ${names} names`,
        text: `${count(names, 'name', 'names')} without a source yet: cite the record or the document it is written in.`,
        button: 'Edit names',
        action: { kind: 'edit' },
      }
    }
    case 'birth':
      // A birth with a phrase alone opens that event for its date.
      return {
        ...base,
        title: 'Add birth',
        text: 'No birth date yet. A year, "about" or "between" is enough.',
        button: 'Add birth',
        action: item.event_id
          ? { kind: 'event', type: 'birth', eventId: item.event_id }
          : { kind: 'event', type: 'birth' },
      }
    case 'death': {
      const why =
        person.living_override === false ? 'Set as deceased' : livingText(person.living_derived)
      return {
        ...base,
        title: 'Add death',
        text: `${why}, but no death is recorded.`,
        button: 'Add death',
        action: { kind: 'event', type: 'death' },
      }
    }
    case 'parents': {
      const missing = missingParentsOf(person)
      const both = missing.father && missing.mother
      return {
        ...base,
        title: both ? 'Add parents' : missing.father ? 'Add father' : 'Add mother',
        text: both ? 'Parents unknown.' : `Only one birth parent is known.`,
        button: both ? 'Add parent' : missing.father ? 'Add father' : 'Add mother',
        action: { kind: 'parents', sex: both ? null : missing.father ? 'male' : 'female' },
      }
    }
    case 'photo': {
      if (item.photo === 'undated')
        return {
          ...base,
          title: 'Date a photo or add a recent one',
          text: 'None of their photos has a date, so how recent they are is unknown.',
          button: 'Show photos',
          action: { kind: 'photos', upload: false },
        }
      const none = item.photo === 'none'
      return {
        ...base,
        title: none ? 'Add a photo' : 'Add a recent photo',
        text: none
          ? 'No photo of them yet.'
          : 'The newest dated photo is more than 10 years old (5 for under-18s).',
        button: 'Add photo',
        action: { kind: 'photos', upload: true },
      }
    }
    case 'sex': {
      // Nothing is set by the patronymic: the one it tells is offered first, and says why.
      const hint = item.sex_hint ?? null
      const male = { button: 'Male', action: { kind: 'sex', sex: 'male' } } as const
      const female = { button: 'Female', action: { kind: 'sex', sex: 'female' } } as const
      const [first, second] = hint?.sex === 'female' ? [female, male] : [male, female]
      return {
        ...base,
        title: 'Set sex',
        text: hint
          ? `${hint.sex === 'female' ? 'Female' : 'Male'} · from the patronymic ${hint.patronymic}.`
          : 'Sex unknown. Relation names (son or daughter) and name forms go by it.',
        button: first.button,
        action: first.action,
        second,
        dismiss,
      }
    }
    case 'patronymic': {
      // From the birth father by the archive's name forms (Settings → Name forms).
      const patronymic = item.name ?? ''
      return {
        ...base,
        title: `Add patronymic: ${patronymic}`,
        text: 'From the father’s given name, by the name forms. It goes in once you save the name.',
        button: 'Add patronymic',
        action: { kind: 'edit', prefill: { patronymic } },
        dismiss,
      }
    }
    case 'surname':
      if (item.name)
        return {
          ...base,
          title: `Add surname: ${item.name}`,
          text: 'The father’s surname, by the name forms. It goes in once you save the name.',
          button: 'Add surname',
          action: { kind: 'edit', prefill: { surname: item.name } },
          dismiss,
        }
      return {
        ...base,
        title: 'Add the surname',
        text: 'Surname unknown. A birth or married surname can go in as its own name.',
        button: 'Edit names',
        action: { kind: 'edit' },
        dismiss,
      }
  }
}

/** The record's next steps, as the server lists them (its `suggestions`), each one an action
 * on this page. */
export function suggestionsFor(person: Person): Suggestion[] {
  return (person.suggestions ?? []).map((item) => present(person, item))
}

/** Sends a suggestion's second answer that hides it ("Not a duplicate", "Not needed", "Keep
 * unknown"); the answer is the record without it. */
export function answerDismiss(personId: string, suggestion: Suggestion): Promise<Person> {
  const { action, kind } = suggestion
  if (action.kind === 'duplicate') return api.notDuplicate(personId, action.personId)
  if (kind === 'sex' || kind === 'patronymic' || kind === 'surname')
    return api.notNeeded(personId, kind)
  return Promise.reject(new Error(`${kind} cannot be dismissed`))
}
