import { icons } from '@inator3000/ui-kit/v2'
import type { Component } from 'vue'
import { isApiError } from '@inator3000/ui-kit/api'
import type {
  DateRead,
  DateValue,
  PlaceAt,
  PlaceMerged,
  PlaceRecord,
  PlaceRef,
  PlaceSummary,
  PlaceType,
} from '../api/contracts'
import { partText } from './dates'
import { fieldErrors } from './errors'

export const PLACE_TYPES: { value: PlaceType; label: string; icon: Component }[] = [
  { value: 'settlement', label: 'Settlement', icon: icons.home },
  { value: 'district', label: 'District', icon: icons.grid },
  { value: 'region', label: 'Region', icon: icons.map },
  { value: 'country', label: 'Country', icon: icons.earth },
  { value: 'parish', label: 'Parish', icon: icons.church },
  { value: 'building', label: 'Building', icon: icons.building },
  { value: 'cemetery', label: 'Cemetery', icon: icons.farm },
  { value: 'other', label: 'Other', icon: icons.places },
]

export function placeTypeLabel(type: PlaceType): string {
  return PLACE_TYPES.find((item) => item.value === type)?.label ?? 'Place'
}

export function placeTypeIcon(type: PlaceType): Component {
  return PLACE_TYPES.find((item) => item.value === type)?.icon ?? icons.places
}

/** How a record shows its place: the full name as of the record's date, and
 * today's when it differs ("now: …"). When the place kept its own name, `now`
 * is only the jurisdiction that changed ("… Myrhorod raion, Poltava oblast").
 * Falls back to the record's own wording. */
export function placeLines(
  place: PlaceAt | null | undefined,
  placeText?: string | null,
): { main: string; now: string | null } | null {
  if (place) {
    return { main: place.name_then, now: changedTail(place.name_then, place.name_now) }
  }
  const text = placeText?.trim()
  return text ? { main: text, now: null } : null
}

function changedTail(then: string, now: string): string | null {
  if (then === now) return null
  const before = then.split(', ')
  const after = now.split(', ')
  let same = 0
  while (same < before.length && same < after.length && before[same] === after[same]) same += 1
  return same > 0 && same < after.length ? `… ${after.slice(same).join(', ')}` : now
}

/** The short name of a record's place (its own name then), or the wording. */
export function placeShort(place: PlaceAt | null | undefined, placeText?: string | null): string {
  return place?.name ?? placeText?.trim() ?? ''
}

/** What a one-line list shows of a record's place: the settlement it lay in, named then
 * ("Oleksandrivka", "Oleksandrivka, Kirovohrad oblast" beside another one), or the wording. */
export function placeSettlement(
  place: PlaceAt | null | undefined,
  placeText?: string | null,
): string {
  return place?.settlement ?? placeText?.trim() ?? ''
}

/**
 * The places that tell competing records apart, one per record: their settlements, unless two
 * different places lie in the same one (two churches of a village), then their own names.
 */
export function placeContrast(
  records: readonly { place?: PlaceAt | null; place_text?: string | null }[],
): string[] {
  const keys = placeKeys(records)
  const settlements = records.map((record) => placeSettlement(record.place, record.place_text))
  const label = new Map<string, string>()
  for (const [index, key] of keys.entries()) {
    const seen = label.get(settlements[index]!)
    if (seen !== undefined && seen !== key)
      return records.map((record) => placeShort(record.place, record.place_text))
    label.set(settlements[index]!, key)
  }
  return settlements
}

/** A record's place with every place it lay in, as named then, or the wording. */
export function placeFull(place: PlaceAt | null | undefined, placeText?: string | null): string {
  return place?.name_then ?? placeText?.trim() ?? ''
}

export function placePath(id: string): string {
  return `/places/${id}`
}

/** "Myrhorod raion, Poltava oblast": the places it lies in, from its full name. */
export function placeWithin(place: Pick<PlaceRef, 'name' | 'full_name'>): string {
  const { name, full_name: full } = place
  if (full === name) return ''
  return full.startsWith(`${name}, `) ? full.slice(name.length + 2) : full
}

/** A record's place as a picker holds it: by its names today. */
export function placeRefOf(at: PlaceAt): PlaceRef {
  return { id: at.id, type: at.type, name: at.name_today, full_name: at.name_now }
}

/** The "then: …" line of a picked place: the record's own reading, when it differs from today's. */
export function placeThen(picked: PlaceRef | null, at: PlaceAt | null | undefined): string | null {
  if (!picked || !at || at.id !== picked.id) return null
  return at.name_then !== picked.full_name ? at.name_then : null
}

/**
 * What tells records' places apart: the places they link when every record links one, else
 * their short names (a linked "Lubny" and a written "Lubny" are the same place).
 */
export function placeKeys(
  records: readonly { place?: PlaceAt | null; place_text?: string | null }[],
): string[] {
  const linked = records.every((record) => record.place)
  return records.map((record) =>
    linked ? record.place!.id : placeShort(record.place, record.place_text),
  )
}

const PLACE_GONE = 'That place is no longer in the archive. Choose it again.'

/**
 * A failed save's field messages (dotted paths: `birth.place_id`), with a gone place
 * (404 `place.not_found` and its `params.path`) on the picker that sent it.
 */
export function placeProblems(error: unknown): Record<string, string> {
  const found = fieldErrors(error)
  if (!isApiError(error) || error.status !== 404) return found
  const detail = (error.body as { detail?: unknown } | null)?.detail
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return found
  const { code, params } = detail as { code?: string; params?: { path?: string } }
  if (code === 'place.not_found' && params?.path)
    found[params.path.replace(/\[(\d+)\]/g, '.$1')] = PLACE_GONE
  return found
}

/**
 * A jurisdiction row on a place's page: the one it lies in today by its name today
 * ("Myrhorod raion, Poltava oblast"), an earlier one as it was named back then.
 */
export function jurisdictionName(parent: {
  parent: PlaceRef
  name_then: string
  current: boolean
}): string {
  return parent.current ? parent.parent.full_name : parent.name_then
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

/** Coordinates to about a metre, for two that may differ by little: "50.02134, 33.94". */
function exactCoordinates(latitude: number, longitude: number): string {
  return [latitude, longitude].map((value) => String(Number(value.toFixed(5)))).join(', ')
}

/** What a place merge does, as sentences, from the server's preview; `dropped`: what the
 * merged place has and the one that stays does not take. */
export function placeMergeLines(
  from: PlaceRecord,
  into: PlaceSummary,
  merged: PlaceMerged,
): { moves: string[]; dropped: string[] } {
  const moves: string[] = []
  const counts: [number, string, string][] = [
    [merged.moved_names, 'name', 'names'],
    [merged.moved_parents, 'jurisdiction', 'jurisdictions'],
    [merged.moved_children, 'place inside', 'places inside'],
    [merged.moved_events, 'event', 'events'],
    [merged.moved_sources, 'source', 'sources'],
    [merged.moved_media, 'photo or scan', 'photos and scans'],
  ]
  const moving = counts.filter(([n]) => n > 0)
  if (moving.length) {
    const one = moving.length === 1 && moving[0]![0] === 1
    moves.push(`${countsText(counts)} ${one ? 'moves' : 'move'} to ${into.name}`)
  }
  if (merged.note_result === 'taken') moves.push(`The note moves to ${into.name}`)
  if (merged.note_result === 'joined')
    moves.push(`The note is added after the note of ${into.name}`)
  if (merged.coordinates_result === 'taken') moves.push(`${into.name} takes the coordinates`)
  if (merged.kept_once)
    moves.push(
      `${countsText([[merged.kept_once, 'name, jurisdiction or place inside', 'names, jurisdictions or places inside']])} both have: kept once`,
    )
  if (merged.name !== into.name) moves.push(`Its name today becomes ${merged.name}`)
  if (!moves.length) moves.push('Nothing moves: this place holds nothing the other lacks')

  const dropped: string[] = []
  if (merged.coordinates_result === 'conflict')
    dropped.push(
      `Both have coordinates, and they differ. ${into.name} keeps ` +
        `${exactCoordinates(merged.latitude!, merged.longitude!)}; ` +
        `${exactCoordinates(from.latitude!, from.longitude!)} of this place are dropped.`,
    )
  if (from.type !== into.type)
    dropped.push(
      `${into.name} keeps its type: ${placeTypeLabel(into.type)}, not ${placeTypeLabel(from.type)}.`,
    )
  const each = [
    ...from.parents.map((row) => row.parent),
    ...from.child_places.map((row) => row.place),
  ]
  if (each.some((place) => place.id === into.id))
    dropped.push('One of the two lies in the other; that link goes.')
  return { moves, dropped }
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
