// The Map page's rules that need no Leaflet: the credit line, the opening view, the counts.

/** OpenStreetMap asks for a way to report what is wrong on the map. */
const REPORT_MAP_ISSUE_URL = 'https://www.openstreetmap.org/fixthemap'
const OSM_COPYRIGHT_URL = 'https://www.openstreetmap.org/copyright'

export function escapeHtml(text: string): string {
  return text.replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!,
  )
}

/**
 * The map's credit as HTML for Leaflet: the server's attribution as plain text (escaped), its
 * «OpenStreetMap» linked to the copyright page, then «Report a map issue».
 */
export function mapAttribution(text: string): string {
  const link = (href: string, label: string) =>
    `<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`
  const credit = escapeHtml(text).replace('OpenStreetMap', link(OSM_COPYRIGHT_URL, 'OpenStreetMap'))
  return `${credit} · ${link(REPORT_MAP_ISSUE_URL, 'Report a map issue')}`
}

type Point = { latitude: number; longitude: number }

/** Metres between two points on the sphere (haversine). */
function distance(a: readonly [number, number], b: readonly [number, number]): number {
  const rad = Math.PI / 180
  const dLat = (b[0] - a[0]) * rad
  const dLon = (b[1] - a[1]) * rad
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLon / 2) ** 2
  return 2 * 6_371_000 * Math.asin(Math.min(1, Math.sqrt(h)))
}

/** How far from the median place a place still belongs to the opening view. */
const NEAR_METRES = 1_500_000

/**
 * The points the map opens on: where most places are, the places within 1,500 km of the median
 * place, when that is at least half of them (a family in Ukraine with relatives in Canada opens
 * on Ukraine; Fit shows all); else every place. ``null`` without places.
 */
export function openingView(places: readonly Point[]): [number, number][] | null {
  if (!places.length) return null
  const median = (values: number[]) => values.sort((a, b) => a - b)[Math.floor(values.length / 2)]!
  const centre: [number, number] = [
    median(places.map((p) => p.latitude)),
    median(places.map((p) => p.longitude)),
  ]
  const all = places.map((p): [number, number] => [p.latitude, p.longitude])
  const near = all.filter((point) => distance(centre, point) < NEAR_METRES)
  return near.length * 2 >= all.length ? near : all
}

/** «11 places · 4 photos» (the photos only while the layer is on). */
export function mapSummary(places: number, photos: number, showPhotos: boolean): string {
  const word = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`
  const text = word(places, 'place', 'places')
  return showPhotos ? `${text} · ${word(photos, 'photo', 'photos')}` : text
}

/** «4 places have no coordinates». */
export function withoutCoordinatesNote(count: number): string {
  return count === 1 ? '1 place has no coordinates' : `${count} places have no coordinates`
}
