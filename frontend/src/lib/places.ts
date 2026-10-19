import type { Component } from 'vue'
import {
  BusinessOutline,
  EarthOutline,
  GridOutline,
  HomeOutline,
  LeafOutline,
  LocationOutline,
  MapOutline,
  PeopleCircleOutline,
} from '@vicons/ionicons5'
import { isApiError } from '@inator/ui-kit/api'
import type { DateRead, DateValue, PlaceAt, PlaceRef, PlaceType } from '../api/contracts'
import { partText } from './dates'
import { fieldErrors } from './errors'

export const PLACE_TYPES: { value: PlaceType; label: string; icon: Component }[] = [
  { value: 'settlement', label: 'Settlement', icon: HomeOutline },
  { value: 'district', label: 'District', icon: GridOutline },
  { value: 'region', label: 'Region', icon: MapOutline },
  { value: 'country', label: 'Country', icon: EarthOutline },
  { value: 'parish', label: 'Parish', icon: PeopleCircleOutline },
  { value: 'building', label: 'Building', icon: BusinessOutline },
  { value: 'cemetery', label: 'Cemetery', icon: LeafOutline },
  { value: 'other', label: 'Other', icon: LocationOutline },
]

export function placeTypeLabel(type: PlaceType): string {
  return PLACE_TYPES.find((item) => item.value === type)?.label ?? 'Place'
}

export function placeTypeIcon(type: PlaceType): Component {
  return PLACE_TYPES.find((item) => item.value === type)?.icon ?? LocationOutline
}

/** How a record shows its place: the full name as of the record's date, and
 * today's when it differs ("now: …"). Falls back to the record's own wording. */
export function placeLines(
  place: PlaceAt | null | undefined,
  placeText?: string | null,
): { main: string; now: string | null } | null {
  if (place) {
    return {
      main: place.name_then,
      now: place.name_now !== place.name_then ? place.name_now : null,
    }
  }
  const text = placeText?.trim()
  return text ? { main: text, now: null } : null
}

/** The short name of a record's place (its own name then), or the wording. */
export function placeShort(place: PlaceAt | null | undefined, placeText?: string | null): string {
  return place?.name ?? placeText?.trim() ?? ''
}

export function placePath(id: string): string {
  return `/places/${id}`
}

/** Where a place lies today without its own name: "Myrhorod raion, Poltava oblast". */
export function placeJurisdiction(place: Pick<PlaceRef, 'name' | 'full_name'>): string {
  if (place.full_name === place.name) return ''
  const own = `${place.name}, `
  return place.full_name.startsWith(own) ? place.full_name.slice(own.length) : place.full_name
}

/**
 * A jurisdiction's own name as it was then ("Myrhorod uyezd" out of "Myrhorod uyezd,
 * Poltava gubernia"), for the one-line chain on a place's page.
 */
function parentNameThen(parent: { parent: PlaceRef; name_then: string }): string {
  const own = parent.parent.name
  if (parent.name_then === own || parent.name_then.startsWith(`${own}, `)) return own
  return parent.name_then.split(', ')[0] ?? parent.name_then
}

/** "In Myrhorod uyezd until 1923 → Myrhorod raion": the ranges of all but today's. */
export function jurisdictionChain(
  parents: { parent: PlaceRef; name_then: string; valid: DateRead | null; current: boolean }[],
): string {
  if (!parents.length) return ''
  const steps = parents.map((item) => {
    const name = parentNameThen(item)
    const range = item.current ? '' : validText(item.valid)
    return range ? `${name} ${range}` : name
  })
  return `In ${steps.join(' → ')}`
}

/** "49.98° N, 33.62° E"; empty without coordinates. */
export function coordinatesText(latitude: number | null, longitude: number | null): string {
  if (latitude === null || longitude === null) return ''
  const part = (value: number, positive: string, negative: string) =>
    `${Math.abs(value).toFixed(2)}° ${value < 0 ? negative : positive}`
  return `${part(latitude, 'N', 'S')}, ${part(longitude, 'E', 'W')}`
}

/** When a name or a jurisdiction held: "until 1919", "from 1919", "1919–1925"; empty = always. */
export function validText(valid: DateRead | null | undefined): string {
  if (!valid) return ''
  if (valid.qualifier === 'to') return valid.display.replace(/^to /, 'until ')
  return valid.display
}

/** The "valid from" / "valid to" inputs of a name or jurisdiction row. */
export interface ValidDraft {
  from: string
  to: string
  julian: boolean
}

/**
 * A stored range as the two inputs show it. A range they cannot say exactly ("abt. 1920",
 * a phrase) reads as its nearest from / to and is kept as recorded until edited.
 */
export function validDraft(valid: DateRead | null | undefined): ValidDraft {
  const draft: ValidDraft = { from: '', to: '', julian: valid?.calendar === 'julian' }
  if (!valid) return draft
  const start = partText(valid.start)
  const end = partText(valid.end)
  switch (valid.qualifier) {
    case 'to':
    case 'before':
      draft.to = start
      break
    case 'from':
    case 'after':
      draft.from = start
      break
    case 'from_to':
    case 'between':
      draft.from = start
      draft.to = end
      break
    default:
      // One year or day ("1921", "abt. 1921"): it held then.
      draft.from = start
      draft.to = start
  }
  return draft
}

/** `{text: "FROM 1919 TO 1925"}`, `"FROM 1919"`, `"TO 1919"`; null when both are empty (always). */
function composeValid(draft: ValidDraft): DateValue | null {
  const tidy = (text: string) => text.trim().replace(/\s+/g, ' ')
  const part = (text: string) => (draft.julian ? `@#DJULIAN@ ${text}` : text)
  const from = tidy(draft.from)
  const to = tidy(draft.to)
  if (from && to) return { text: `FROM ${part(from)} TO ${part(to)}` }
  if (from) return { text: `FROM ${part(from)}` }
  if (to) return { text: `TO ${part(to)}` }
  return null
}

/**
 * What a row sends: the recorded range itself while its inputs still read as loaded (so
 * an untouched "abt. 1921" or a phrase is not rewritten), else the inputs composed.
 */
export function validValue(
  recorded: DateRead | null | undefined,
  loaded: ValidDraft,
  draft: ValidDraft,
): DateValue | null {
  if (recorded && draft.from === loaded.from && draft.to === loaded.to) {
    // The parts, not the text: lossless for every qualifier, calendar and phrase.
    return {
      qualifier: recorded.qualifier,
      start: recorded.start,
      end: recorded.end,
      calendar: recorded.calendar,
      phrase: recorded.phrase,
    }
  }
  return composeValid(draft)
}

/** "4 events, 1 source and 2 places inside": the non-zero parts, joined in words. */
export function countsText(parts: [number, string, string][]): string {
  const words = parts.filter(([n]) => n > 0).map(([n, one, many]) => `${n} ${n === 1 ? one : many}`)
  if (words.length < 2) return words.join('')
  return `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`
}

/**
 * Field messages of a place write: a 422's paths (`names.1.valid`, `latitude`) and the
 * 404 of an unknown parent (`parents.0.parent_id`, `into`).
 */
export function placeProblems(error: unknown): Record<string, string> {
  const found = fieldErrors(error)
  if (isApiError(error) && error.status === 404) {
    const detail = (error.body as { detail?: unknown } | null)?.detail as
      | { code?: string; params?: { path?: string } }
      | undefined
    const path = detail?.params?.path
    if (detail?.code === 'place.not_found' && path)
      found[path.replace(/\[(\d+)\]/g, '.$1')] = 'That place is no longer in the archive.'
  }
  return found
}

/** The counts of a 409 `place.in_use`, or null for any other answer. */
export function placeInUse(
  error: unknown,
): { events: number; sources: number; children: number } | null {
  if (!isApiError(error) || error.status !== 409) return null
  const detail = (error.body as { detail?: unknown } | null)?.detail as
    | { code?: string; params?: Record<string, unknown> }
    | undefined
  if (detail?.code !== 'place.in_use') return null
  const n = (key: string) => Number(detail.params?.[key] ?? 0) || 0
  return { events: n('events'), sources: n('sources'), children: n('children') }
}
