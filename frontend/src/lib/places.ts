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
import type { PlaceAt, PlaceRef, PlaceType } from '../api/contracts'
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

/** "Myrhorod raion, Poltava oblast": the places it lies in, from its full name. */
export function placeWithin(place: Pick<PlaceRef, 'name' | 'full_name'>): string {
  const { name, full_name: full } = place
  if (full === name) return ''
  return full.startsWith(`${name}, `) ? full.slice(name.length + 2) : full
}

/**
 * A record's place as a picker holds it: by its names today. `PlaceAtOut` has no own name of
 * today, so it is read from the full name when the place was renamed since the record.
 */
export function placeRefOf(at: PlaceAt): PlaceRef {
  const now = at.name_now
  const kept = now === at.name || now.startsWith(`${at.name}, `)
  return {
    id: at.id,
    type: at.type,
    name: kept ? at.name : (now.split(', ')[0] ?? now),
    full_name: now,
  }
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
