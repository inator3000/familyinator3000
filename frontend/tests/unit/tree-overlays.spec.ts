import { describe, expect, it } from 'vitest'
import {
  blocksPath,
  drawnFrame,
  generationLabel,
  type GenerationRow,
  labelOverCard,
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

describe('a label over a card', () => {
  // A desktop label at the left edge, 60 × 21 px, on a row centred 200 px down.
  const label = { left: 12, right: 72, top: 189.5, bottom: 210.5 }
  const card = { x: 0, y: 0, w: 180, h: 56 }

  it('yields where a card lies under it, at the zoom and pan drawn', () => {
    // At k = 1 the card spans 40…220 across and 172…228 down: under the label.
    expect(labelOverCard(label, [card], { x: 40, y: 172, k: 1 })).toBe(true)
    // Zoomed in, the card's left part reaches the label from far to its right.
    expect(labelOverCard(label, [{ ...card, x: 100 }], { x: -100, y: 172, k: 1.2 })).toBe(true)
  })

  it('stays where every card is clear of it: past its right edge, above or below it', () => {
    expect(labelOverCard(label, [card], { x: 72, y: 172, k: 1 })).toBe(false)
    expect(labelOverCard(label, [card], { x: 0, y: 211, k: 1 })).toBe(false)
    expect(labelOverCard(label, [card], { x: 0, y: 100, k: 1.5 })).toBe(false)
    expect(labelOverCard(label, [], { x: 0, y: 0, k: 1 })).toBe(false)
  })
})

describe('the minimap', () => {
  // 2000 × 800, 5:2: the widest shape that still keeps its proportions.
  const bounds = { minX: -400, minY: 0, maxX: 1600, maxY: 800 }
  const map = minimapScale(bounds, 200, 120)

  it('keeps the tree’s proportions inside its box', () => {
    expect(map.w).toBeCloseTo(200)
    expect(map.h).toBeCloseTo(80)
  })

  it('keeps a tree of ordinary shape exactly as it was: one scale, the same size', () => {
    // 1.6 : 1, bound by the height: 0.12 map pixels per layout unit, 192 × 120.
    const ordinary = minimapScale({ minX: 0, minY: 0, maxX: 1600, maxY: 1000 }, 200, 120)
    expect(ordinary.sx).toBe(0.12)
    expect(ordinary.sy).toBe(0.12)
    expect(ordinary.w).toBeCloseTo(192, 9)
    expect(ordinary.h).toBeCloseTo(120, 9)
    // 3:4, the narrowest that keeps its proportions.
    const narrowest = minimapScale({ minX: 0, minY: 0, maxX: 900, maxY: 1200 }, 200, 120)
    expect(narrowest.sx).toBe(narrowest.sy)
    expect(narrowest.w).toBeCloseTo(90, 9)
  })

  it('fills a 5:2 box with a wide, shallow tree, stretched down to its full height', () => {
    // 9 : 1, six rows across 5400 layout units.
    const wide = { minX: 0, minY: 0, maxX: 5400, maxY: 600 }
    const desktop = minimapScale(wide, 200, 120)
    expect([desktop.w, desktop.h]).toEqual([200, 80])
    expect(desktop.sx).toBeCloseTo(200 / 5400, 9)
    expect(desktop.sy).toBeCloseTo(80 / 600, 9)
    expect(desktop.sy).toBeGreaterThan(desktop.sx * 3)
    // A card in each corner reaches the map's edges.
    const corners = [
      { x: 0, y: 0, w: 270, h: 60 },
      { x: 5130, y: 540, w: 270, h: 60 },
    ]
    expect(blocksPath(corners, desktop)).toBe('M0 0h10v8h-10zM190 72h10v8h-10z')
    const phone = minimapScale(wide, 128, 80)
    expect(phone.w).toBe(128)
    expect(phone.h).toBeCloseTo(51.2, 9)
  })

  it('jumps a wide tree’s centre to the visible centre from the map’s centre, and back', () => {
    const wide = { minX: -200, minY: 100, maxX: 5200, maxY: 700 }
    const map = minimapScale(wide, 200, 120)
    const visible = { left: 0, top: 0, right: 1000, bottom: 700 }
    const view = { x: 40, y: -30, k: 0.5 }
    const next = viewCentredOn(100, 40, view, visible, map)
    expect(next.k).toBe(0.5)
    // The tree's centre, layout (2500, 400), at the visible centre (500, 350).
    expect(next.x + 2500 * next.k).toBeCloseTo(500, 9)
    expect(next.y + 400 * next.k).toBeCloseTo(350, 9)
    const frame = viewFrame(next, visible, map)
    expect(frame.x + frame.w / 2).toBeCloseTo(100, 9)
    expect(frame.y + frame.h / 2).toBeCloseTo(40, 9)
    // The view is 2000 × 1400 layout units: 2000 across, 1400 down at each axis's own scale.
    expect(frame.w).toBeCloseTo(2000 * map.sx, 9)
    expect(frame.h).toBeCloseTo(1400 * map.sy, 9)
  })

  it('gives a deep, narrow line a 3:4 box, stretched across to its full width', () => {
    // One card a generation, twelve generations down.
    const line = { minX: 0, minY: 0, maxX: 170, maxY: 12 * 116 }
    const desktop = minimapScale(line, 200, 120)
    expect([desktop.w, desktop.h]).toEqual([90, 120])
    expect(desktop.sx).toBeCloseTo(90 / 170, 9)
    expect(desktop.sy).toBeCloseTo(120 / (12 * 116), 9)
    const phone = minimapScale(line, 128, 80)
    expect([phone.w, phone.h]).toEqual([60, 80])
  })

  it('draws the frame inside the map with all four sides when the view is larger', () => {
    const map = { w: 200, h: 80 }
    // Taller than the tree: the frame's top and bottom lie past the map's.
    expect(drawnFrame({ x: 40, y: -30, w: 60, h: 140 }, map, 1.25)).toEqual({
      x: 40,
      y: 0.625,
      w: 60,
      h: 78.75,
    })
    // Panned past the left edge, and larger both ways.
    expect(drawnFrame({ x: -50, y: 10, w: 80, h: 30 }, map, 1.25)).toEqual({
      x: 0.625,
      y: 10,
      w: 29.375,
      h: 30,
    })
    expect(drawnFrame({ x: -10, y: -10, w: 400, h: 400 }, map, 1)).toEqual({
      x: 0.5,
      y: 0.5,
      w: 199,
      h: 79,
    })
    // A sliver at the edge is drawn at the least width, inside the map; a view clear of the
    // tree draws none.
    expect(drawnFrame({ x: 199.5, y: 10, w: 30, h: 20 }, map, 1)).toEqual({
      x: 185.5,
      y: 10,
      w: 14,
      h: 20,
    })
    expect(drawnFrame({ x: 210, y: 10, w: 30, h: 20 }, map, 1)).toBeNull()
    expect(drawnFrame({ x: 10, y: -40, w: 30, h: 40 }, map, 1)).toBeNull()
  })

  it('draws a narrow or low frame at the least size, centred on the view and inside the map', () => {
    const map = { w: 128, h: 51 }
    // A phone on a wide tree: the view is a 3 px column, full height.
    expect(drawnFrame({ x: 60, y: -5, w: 3, h: 70 }, map, 1.25)).toEqual({
      x: 54.5,
      y: 0.625,
      w: 14,
      h: 49.75,
    })
    // Low as well: both sides grow about the view's centre.
    const low = drawnFrame({ x: 30, y: 20, w: 4, h: 2 }, map, 1.25)!
    expect(low).toEqual({ x: 25, y: 14, w: 14, h: 14 })
    // At the map's edges the grown frame stays inside it.
    expect(drawnFrame({ x: 1, y: 48, w: 2, h: 2 }, map, 1)).toEqual({
      x: 0.5,
      y: 36.5,
      w: 14,
      h: 14,
    })
    expect(drawnFrame({ x: 126, y: 0, w: 1.5, h: 51 }, map, 1)).toEqual({
      x: 113.5,
      y: 0.5,
      w: 14,
      h: 50,
    })
    // A frame at least that large is drawn as it is.
    expect(drawnFrame({ x: 40, y: 10, w: 14, h: 20 }, map, 1)).toEqual({
      x: 40,
      y: 10,
      w: 14,
      h: 20,
    })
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
