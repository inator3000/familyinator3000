import { describe, expect, it } from 'vitest'
import {
  generationLabel,
  type GenerationRow,
  minimapScale,
  placeLabels,
  thinRows,
  treeOverflows,
  viewCentredOn,
  viewFrame,
} from '../../src/lib/treeOverlays'

// Generation labels (#42) and the minimap's frame (#41), over the layout's rows and bounds.

const olena = { given: 'Olena', isHome: false }

describe('generation labels', () => {
  it('names each generation from the focus, the greats as the kin names do', () => {
    const labels = [-6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5].map((g) => generationLabel(g, olena))
    expect(labels).toEqual([
      '4th great-grandparents',
      '3rd great-grandparents',
      'Great-great-grandparents',
      'Great-grandparents',
      'Grandparents',
      'Parents',
      'Olena',
      'Children',
      'Grandchildren',
      'Great-grandchildren',
      'Great-great-grandchildren',
      '3rd great-grandchildren',
    ])
  })

  it('calls the focus row "You" when the focus is the Home person', () => {
    expect(generationLabel(0, { given: 'Olena', isHome: true })).toBe('You')
    expect(generationLabel(-1, { given: 'Olena', isHome: true })).toBe('Parents')
  })

  it('spells ordinals the English way far up a pedigree', () => {
    expect(generationLabel(-13, olena)).toBe('11th great-grandparents')
    expect(generationLabel(-23, olena)).toBe('21st great-grandparents')
    expect(generationLabel(-24, olena)).toBe('22nd great-grandparents')
  })
})

// Rows every 116 units (a desktop card and its gap), the focus in the middle.
const rows: GenerationRow[] = [-3, -2, -1, 0, 1, 2, 3].map((generation) => ({
  generation,
  centre: 30 + (generation + 3) * 116,
}))
const label = (g: number) => generationLabel(g, olena)

describe('thinning labels when rows get close', () => {
  it('keeps every row while they are far enough apart', () => {
    expect(thinRows(rows, 1, 40)).toEqual(rows)
  })

  it('skips rows so that labels never come closer than the gap, and keeps the focus row', () => {
    for (const k of [0.3, 0.2, 0.1, 0.05]) {
      const kept = thinRows(rows, k, 40)
      expect(kept.some((row) => row.generation === 0)).toBe(true)
      expect(kept.length).toBeLessThan(rows.length)
      for (let i = 1; i < kept.length; i++)
        expect((kept[i]!.centre - kept[i - 1]!.centre) * k).toBeGreaterThanOrEqual(40)
    }
    // Zoomed far out only the focus row is left.
    expect(thinRows(rows, 0.05, 40).map((row) => row.generation)).toEqual([0])
  })

  it('keeps the focus row even when it is not in the middle', () => {
    const lopsided = rows.map((row) => ({ ...row, generation: row.generation + 3 }))
    const kept = thinRows(lopsided, 0.2, 40)
    expect(kept[0]!.generation).toBe(0)
  })
})

describe('placing labels on screen', () => {
  it('draws labels only for rows inside the free band, centred on their rows', () => {
    // The band from 100 to 400: generations whose centre ± 16 falls outside get no label.
    const placed = placeLabels(
      rows,
      { x: 0, y: 0, k: 1 },
      {
        top: 100,
        bottom: 400,
        extent: 32,
        minGap: 40,
        label,
      },
    )
    expect(placed.map((p) => [p.text, p.y])).toEqual([
      ['Grandparents', 146],
      ['Parents', 262],
      ['Olena', 378],
    ])
  })

  it('follows the view: a pan down moves the labels with the rows', () => {
    const placed = placeLabels(
      rows,
      { x: -500, y: 200, k: 0.5 },
      {
        top: 0,
        bottom: 1000,
        extent: 32,
        minGap: 40,
        label,
      },
    )
    expect(placed.find((p) => p.generation === 0)!.y).toBe(200 + (30 + 3 * 116) * 0.5)
  })
})

describe('the minimap', () => {
  const bounds = { minX: -400, minY: 0, maxX: 1600, maxY: 600 }
  const map = minimapScale(bounds, 200, 120)

  it('keeps the tree’s proportions inside its box', () => {
    expect(map.w).toBeCloseTo(200)
    expect(map.h).toBeCloseTo(60)
  })

  it('shows only when the tree does not fit at the current zoom', () => {
    const room = { left: 112, top: 60, right: 900, bottom: 600 }
    expect(treeOverflows(bounds, 0.3, room)).toBe(false)
    expect(treeOverflows(bounds, 0.5, room)).toBe(true)
  })

  it('frames the visible part, and a point on the map centres the canvas there', () => {
    const visible = { left: 0, top: 0, right: 900, bottom: 600 }
    const view = { x: 300, y: 50, k: 1 }
    const frame = viewFrame(view, visible, map)
    // The screen's top-left is layout (-300, -50): 10 map pixels right of the tree's left edge.
    expect(frame.x).toBeCloseTo(10)
    expect(frame.y).toBeCloseTo(-5)
    expect(frame.w).toBeCloseTo(90)
    expect(frame.h).toBeCloseTo(60)
    // Jump to the map's centre: the frame is then centred on that point.
    const next = viewCentredOn(100, 30, view, visible, map)
    expect(next.k).toBe(1)
    const moved = viewFrame(next, visible, map)
    expect(moved.x + moved.w / 2).toBeCloseTo(100)
    expect(moved.y + moved.h / 2).toBeCloseTo(30)
  })
})
