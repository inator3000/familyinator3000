import { flushPromises } from '@vue/test-utils'
import type { PlaceAt, PlaceSummary } from '../../src/api/contracts'

const SOROCHYNTSI_ID = '01a1566f-0000-7000-8000-0000000000f1'
export const LUBNY_ID = '01a1566f-0000-7000-8000-0000000000f2'
export const POLTAVA_OBLAST_ID = '01a1566f-0000-7000-8000-0000000000f3'
export const NEW_PLACE_ID = '01a1566f-0000-7000-8000-0000000000f9'

function placeSummary(fields: Partial<PlaceSummary> & { id: string; name: string }) {
  return {
    type: 'settlement',
    full_name: fields.name,
    other_names: [],
    events: 0,
    people: 0,
    children: 0,
    ...fields,
  } as PlaceSummary
}

export const SOROCHYNTSI = placeSummary({
  id: SOROCHYNTSI_ID,
  name: 'Velyki Sorochyntsi',
  full_name: 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
  other_names: ['Sorochintsy', 'Великі Сорочинці'],
})
export const LUBNY = placeSummary({
  id: LUBNY_ID,
  name: 'Lubny',
  full_name: 'Lubny, Lubny raion, Poltava oblast',
})
export const POLTAVA_OBLAST = placeSummary({
  id: POLTAVA_OBLAST_ID,
  type: 'region',
  name: 'Poltava oblast',
})

/** Velyki Sorochyntsi as a 1921 record has it: then a uyezd of a gubernia. */
export function sorochyntsiAt(fields: Partial<PlaceAt> = {}): PlaceAt {
  return {
    id: SOROCHYNTSI_ID,
    type: 'settlement',
    name: 'Velyki Sorochyntsi',
    name_today: 'Velyki Sorochyntsi',
    name_then: 'Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
    name_now: 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
    ...fields,
  }
}

export const placePage = (items: PlaceSummary[]) =>
  Response.json({ items, next_cursor: null, has_more: false, total: items.length })

/** A reply the test answers later. */
export function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

export function requestOf(input: unknown, init?: RequestInit): Request {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  return new Request(url, input instanceof Request ? input : init)
}

/** The fieldset of a `FormField group` by the start of its legend. */
export function groupNamed(legend: string): HTMLFieldSetElement {
  const found = [...document.body.querySelectorAll('fieldset')].find((set) =>
    set.querySelector('legend')?.textContent?.trim().startsWith(legend),
  )
  if (!found) throw new Error(`no ${legend} group`)
  return found
}

/** Waits out a search box's debounce. */
export async function debounce(ms = 250) {
  await new Promise((resolve) => setTimeout(resolve, ms))
  await flushPromises()
}
