import { describe, expect, it } from 'vitest'
import type { PlaceAt } from '../../src/api/contracts'
import { jurisdictionName, placeLines } from '../../src/lib/places'

function at(name_then: string, name_now: string): PlaceAt {
  return {
    id: 'p1',
    type: 'settlement',
    name: name_then.split(', ')[0] ?? name_then,
    name_today: name_now.split(', ')[0] ?? name_now,
    name_then,
    name_now,
  }
}

describe('placeLines', () => {
  it('shows only the jurisdiction that changed when the place kept its name', () => {
    const lines = placeLines(
      at(
        'Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
        'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
      ),
    )
    expect(lines).toEqual({
      main: 'Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
      now: '… Myrhorod raion, Poltava oblast',
    })
  })

  it('shows the whole name now when the place itself was renamed', () => {
    const lines = placeLines(
      at('Sorochintsy, Myrhorod uyezd', 'Velyki Sorochyntsi, Myrhorod raion'),
    )
    expect(lines?.now).toBe('Velyki Sorochyntsi, Myrhorod raion')
  })

  it('shows the whole name now when today it lies in fewer places', () => {
    expect(placeLines(at('Lubny, Lubny uyezd', 'Lubny'))?.now).toBe('Lubny')
  })

  it('has no now line when nothing changed, and falls back to the wording', () => {
    expect(placeLines(at('Kyiv', 'Kyiv'))?.now).toBeNull()
    expect(placeLines(null, ' Poltava ')).toEqual({ main: 'Poltava', now: null })
    expect(placeLines(null, '')).toBeNull()
  })
})

describe('jurisdictionName', () => {
  const raion = {
    id: 'r1',
    type: 'district' as const,
    name: 'Myrhorod raion',
    full_name: 'Myrhorod raion, Poltava oblast',
  }

  it('reads the jurisdiction of today by its names today, an earlier one as it was then', () => {
    // From 1923 the raion lay in Poltava gubernia; the "Today" row must not say so.
    const then = 'Myrhorod raion, Poltava gubernia'
    expect(jurisdictionName({ parent: raion, name_then: then, current: true })).toBe(
      'Myrhorod raion, Poltava oblast',
    )
    expect(jurisdictionName({ parent: raion, name_then: then, current: false })).toBe(then)
  })
})
