import { describe, expect, it } from 'vitest'
import { mapAttribution, mapSummary, openingView, withoutCoordinatesNote } from '../../src/lib/map'

const at = (latitude: number, longitude: number) => ({ latitude, longitude })

describe('the map credit', () => {
  it('links OpenStreetMap’s copyright page and offers to report a map issue', () => {
    const html = mapAttribution('© OpenStreetMap contributors')
    const credit = document.createElement('div')
    credit.innerHTML = html
    expect(credit.textContent).toBe('© OpenStreetMap contributors · Report a map issue')
    const links = [...credit.querySelectorAll('a')].map((a) => [a.textContent, a.href])
    expect(links).toEqual([
      ['OpenStreetMap', 'https://www.openstreetmap.org/copyright'],
      ['Report a map issue', 'https://www.openstreetmap.org/fixthemap'],
    ])
  })

  it('shows a self-hoster’s attribution as text, never as markup', () => {
    const credit = document.createElement('div')
    credit.innerHTML = mapAttribution('<img src=x onerror=alert(1)> Tiles & more')
    expect(credit.querySelector('img')).toBeNull()
    expect(credit.textContent).toContain('<img src=x onerror=alert(1)> Tiles & more')
  })
})

describe('where the map opens', () => {
  it('opens on where most places are, leaving a far relative to Fit', () => {
    const ukraine = [at(49.99, 33.94), at(50.45, 30.52), at(49.84, 24.03), at(49.59, 34.55)]
    const view = openingView([...ukraine, at(43.65, -79.38), at(49.9, -97.14)])
    expect(view).toEqual(ukraine.map((p) => [p.latitude, p.longitude]))
  })

  it('opens on every place when they are spread out', () => {
    const spread = [at(50.45, 30.52), at(43.65, -79.38), at(-33.87, 151.21)]
    expect(openingView(spread)).toHaveLength(3)
    expect(openingView([])).toBeNull()
  })
})

describe('the map’s counts', () => {
  it('counts photos only while their layer is on', () => {
    expect(mapSummary(11, 4, false)).toBe('11 places')
    expect(mapSummary(11, 4, true)).toBe('11 places · 4 photos')
    expect(mapSummary(1, 1, true)).toBe('1 place · 1 photo')
    expect(withoutCoordinatesNote(1)).toBe('1 place has no coordinates')
    expect(withoutCoordinatesNote(4)).toBe('4 places have no coordinates')
  })
})
