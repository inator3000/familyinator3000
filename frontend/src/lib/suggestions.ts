import type { Person } from '../api/contracts'
import { livingText } from './living'
import { conflictTexts } from './people'

/** What a suggestion opens: the event sheet, the add-relative sheet, the edit sheet or
 * the competing records on the timeline. */
type SuggestionAction =
  | { kind: 'event'; type: 'birth' | 'death' }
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
