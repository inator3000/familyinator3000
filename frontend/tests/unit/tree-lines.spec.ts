import { describe, expect, it } from 'vitest'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  type Segment,
  type TreeInput,
  type TreeLayout,
} from '../../src/lib/treeLayout'
import { lineCrossings, wirePaths } from '../../src/lib/treeLines'
import blood from '../fixtures/lysenko-taras-blood-3-2.json'

type Connector = TreeLayout['connectors'][number]

function connector(id: string, parts: Partial<Connector>): Connector {
  return { familyId: id, join: null, stem: null, bar: null, drops: [], links: [], ...parts }
}

function layoutOf(connectors: Connector[], options = DESKTOP_LAYOUT): TreeLayout {
  return {
    nodes: [],
    connectors,
    labels: [],
    bounds: { minX: 0, minY: 0, maxX: 0, maxY: 0 },
    personNode: new Map(),
    downMarked: new Set(),
    ghostless: new Set(),
    newerOnTop: false,
    options,
  }
}

const v = (x: number, y1: number, y2: number, dashed = false): Segment => ({
  x1: x,
  y1,
  x2: x,
  y2,
  dashed,
})
const h = (y: number, x1: number, x2: number, dashed = false): Segment => ({
  x1,
  y1: y,
  x2,
  y2: y,
  dashed,
})

/** The arcs of a path: their end points and radii. */
function arcs(d: string) {
  return [...d.matchAll(/A([\d.-]+) ([\d.-]+) 0 0 1 ([\d.-]+) ([\d.-]+)/g)].map((m) => ({
    rx: Number(m[1]),
    ry: Number(m[2]),
    x: Number(m[3]),
    y: Number(m[4]),
  }))
}

describe('line jumps', () => {
  // A family's bar at y 100 from x 0 to 300, and another family's stem coming down through it.
  const bar = connector('a', {
    bar: h(100, 0, 300),
    drops: [{ key: 'k', segment: v(0, 100, 150) }],
  })
  const through = connector('b', { stem: v(120, 40, 140) })

  it('finds a vertical line passing through a horizontal one', () => {
    const crossings = lineCrossings(layoutOf([bar, through]))
    expect(crossings.map(({ x, y }) => ({ x, y }))).toEqual([{ x: 120, y: 100 }])
  })

  it('hops the horizontal line over the crossing with an arc of the layout radius, bulging up', () => {
    for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const { solid } = wirePaths(layoutOf([bar, through], options), options.jump)
      const hop = arcs(solid)
      expect(hop).toHaveLength(2)
      // Up to the top of the hop above the crossing, then back down to the line.
      expect(hop[0]).toEqual({ rx: options.jump, ry: options.jump, x: 120, y: 100 - options.jump })
      expect(hop[1]).toEqual({ rx: options.jump, ry: options.jump, x: 120 + options.jump, y: 100 })
      expect(solid).toContain(`H${120 - options.jump}`)
      // The line still runs end to end.
      expect(solid.startsWith('M0 100')).toBe(true)
      expect(solid).toContain('H300')
    }
    expect(DESKTOP_LAYOUT.jump).toBe(5)
    expect(COMPACT_LAYOUT.jump).toBe(4)
  })

  it('keeps junctions plain: a T, a corner and a drop from its own bar', () => {
    const t = connector('t', { stem: v(150, 40, 100) }) // ends on the bar
    const corner = connector('c', {
      links: [{ key: 'x', segments: [h(100, 300, 400, true), v(400, 100, 160, true)] }],
    })
    const layout = layoutOf([bar, t, corner])
    expect(lineCrossings(layout)).toEqual([])
    const { solid, dashed } = wirePaths(layout, 5)
    expect(arcs(solid)).toEqual([])
    expect(arcs(dashed)).toEqual([])
  })

  it('draws a crossing plain where a hop would bend a junction or a line end', () => {
    // A drop leaves the bar 2 px from a crossing; a dashed link leaves its stem (x 58) 2 px
    // from another.
    const near = connector('n', { drops: [{ key: 'j', segment: v(122, 100, 150) }] })
    const link = connector('l', {
      links: [{ key: 'x', segments: [h(60, 58, 10, true), v(10, 60, 90, true)] }],
    })
    const across = connector('s', { stem: v(56, 20, 90) })
    const layout = layoutOf([bar, through, near, link, across])
    expect(
      lineCrossings(layout)
        .map((c) => c.x)
        .sort(),
    ).toEqual([120, 56].sort())
    const { solid, dashed } = wirePaths(layout, 5)
    expect(arcs(solid)).toEqual([])
    expect(arcs(dashed)).toEqual([])
    expect(solid).toContain('M0 100H300')
    expect(dashed).toContain('M10 60H58')
  })

  it('draws a dashed line hopping as a dashed line', () => {
    const link = connector('l', {
      links: [{ key: 'x', segments: [h(80, 0, 200, true), v(200, 80, 150, true)] }],
    })
    const stem = connector('s', { stem: v(60, 20, 120) })
    const { solid, dashed } = wirePaths(layoutOf([link, stem]), 5)
    expect(arcs(dashed)).toHaveLength(2)
    expect(arcs(solid)).toEqual([])
  })

  it('keeps a line that is not a blood line in its own path, plain or dashed, hopping the same way', () => {
    const quiet = (s: Segment): Segment => ({ ...s, quiet: true })
    const link = connector('l', {
      links: [{ key: 'x', segments: [quiet(h(80, 0, 200)), quiet(v(200, 80, 150))] }],
    })
    const step = connector('s', {
      links: [{ key: 'y', segments: [quiet(h(90, 300, 400, true)), quiet(v(400, 90, 150, true))] }],
    })
    const stem = connector('t', { stem: v(60, 20, 120) })
    const paths = wirePaths(layoutOf([link, step, stem]), 5)
    expect(arcs(paths.quiet)).toHaveLength(2)
    expect(paths.quiet).toContain('V150')
    expect(paths.quietDashed).toBe('M300 90H400M400 90V150')
    expect(paths.solid).toBe('M60 20V120')
    expect(paths.dashed).toBe('')
  })

  it('bridges crossings closer than two radii with one hop', () => {
    const near = [
      connector('b1', { stem: v(120, 40, 140) }),
      connector('b2', { stem: v(126, 40, 140) }),
    ]
    const { solid } = wirePaths(layoutOf([bar, ...near]), 5)
    const hop = arcs(solid)
    expect(hop).toHaveLength(2)
    expect(hop[0]!.x).toBe(120)
    expect(hop[1]!.x).toBe(131)
    expect(solid).toContain('H126')
  })

  it('bulges toward the top of the screen with newer generations on top too', () => {
    const tree = blood as unknown as TreeInput
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const crossings = lineCrossings(layout)
      expect(crossings.length).toBeGreaterThan(0)
      const { solid, dashed } = wirePaths(layout, DESKTOP_LAYOUT.jump)
      const tops = arcs(solid + dashed).filter((_, i) => i % 2 === 0)
      expect(tops).toHaveLength(crossings.length)
      for (const top of tops) {
        const crossing = crossings.find((c) => c.x === top.x)!
        expect(top.y).toBe(crossing.y - DESKTOP_LAYOUT.jump)
      }
    }
  })
})
