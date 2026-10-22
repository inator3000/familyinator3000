import type { Person, PersonEvent } from '../api/contracts'
import type { components } from '../api/generated/openapi'
import { placeContrast, placeKeys } from './places'
import { PROOF_LABELS, type ProofState } from './sources'

type Citation = components['schemas']['CitationOut']
export type SourceRef = components['schemas']['SourceRefOut']

/** The legend's four marks: the three proof states and PR4's living dot. */
export type MarkState = ProofState | 'living'

export const LEGEND: { state: MarkState; label: string }[] = [
  { state: 'confirmed', label: PROOF_LABELS.confirmed },
  { state: 'unconfirmed', label: PROOF_LABELS.unconfirmed },
  { state: 'conflicting', label: PROOF_LABELS.conflicting },
  { state: 'living', label: 'Living' },
]

/** One badge per distinct source, in the order the citations come. */
export function citedSources(citations: readonly Citation[] | null | undefined): SourceRef[] {
  const seen = new Set<string>()
  const sources: SourceRef[] = []
  for (const citation of citations ?? []) {
    if (seen.has(citation.source.id)) continue
    seen.add(citation.source.id)
    sources.push(citation.source)
  }
  return sources
}

/**
 * One of the person's own facts: an event where they are a principal (their families' events
 * come as principal too). A part as witness or godparent is on the timeline but is not their
 * fact — the same rule as `sourced`, `unsourced_events` and the People `unsourced` filter.
 */
export function isOwnFact(event: Pick<PersonEvent, 'role'>): boolean {
  return event.role === 'principal'
}

/** The person's own facts (their events and every name) by state. */
export function proofCounts(person: Pick<Person, 'events' | 'names'>): Record<ProofState, number> {
  const counts: Record<ProofState, number> = { confirmed: 0, unconfirmed: 0, conflicting: 0 }
  for (const fact of [...person.events.filter(isOwnFact), ...person.names]) counts[fact.proof] += 1
  return counts
}

/**
 * "1921 (S1) vs 1923 (S2)": what tells competing records apart — the date when every record
 * has its own, else the place when every record has its own, else the date as recorded —
 * each with its sources. Claims come preferred first.
 */
export function claimComparison(
  claims: readonly PersonEvent[],
): { id: string; text: string; sources: SourceRef[] }[] {
  const dates = claims.map((claim) => claim.date?.display ?? '')
  const places = placeKeys(claims)
  const distinct = (values: string[]) =>
    values.every(Boolean) && new Set(values).size === values.length
  const byPlace = !distinct(dates) && distinct(places)
  const shown = byPlace ? placeContrast(claims) : dates
  return claims.map((claim, index) => ({
    id: claim.id,
    text: shown[index] || 'no date',
    sources: citedSources(claim.citations),
  }))
}

/** The accessible name of a source badge: "Source S1: Metric book, Transfiguration Church". */
export function sourceBadgeLabel(source: Pick<SourceRef, 'label' | 'title'>): string {
  return `Source ${source.label}: ${source.title}`
}
