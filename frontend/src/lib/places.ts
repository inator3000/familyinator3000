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
import type { PlaceAt, PlaceType } from '../api/contracts'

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

export function placePath(id: string): string {
  return `/places/${id}`
}
