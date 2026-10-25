import { describe, expect, it } from 'vitest'
import {
  bridgeAir,
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  MINI_DESKTOP_LAYOUT,
  MINI_LAYOUT,
  type Segment,
  type TreeInput,
  type TreeLayout,
} from '../../src/lib/treeLayout'
import { doubleOffset, lineCrossings, wirePaths } from '../../src/lib/treeLines'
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

  it('hops the horizontal line over the crossing with a bridge of the layout radii, bulging up', () => {
    for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const [wide, high] = [options.bridge, options.jump]
      const { solid } = wirePaths(layoutOf([bar, through], options), options.jump, options.bridge)
      const hop = arcs(solid)
      expect(hop).toHaveLength(2)
      // Up to the top of the hop above the crossing, then back down to the line.
      expect(hop[0]).toEqual({ rx: wide, ry: high, x: 120, y: 100 - high })
      expect(hop[1]).toEqual({ rx: wide, ry: high, x: 120 + wide, y: 100 })
      expect(solid).toContain(`H${120 - wide}`)
      // The line still runs end to end.
      expect(solid.startsWith('M0 100')).toBe(true)
      expect(solid).toContain('H300')
    }
    expect(DESKTOP_LAYOUT.jump).toBe(5)
    expect(COMPACT_LAYOUT.jump).toBe(4)
  })

  // Misaka 19348: the bridge hugged the line it jumps, so the two read as one. Stroke widths
  // as drawn: 1.5 px on the canvas (TreeDrawing `.fam-tree__wires`) and in the export.
  const AIR = [
    [DESKTOP_LAYOUT, 6],
    [COMPACT_LAYOUT, 4.5],
    [MINI_DESKTOP_LAYOUT, 6],
    [MINI_LAYOUT, 3],
  ] as const

  it('stands a bridge clear of the line it jumps, and flatter under a lane packed close above', () => {
    for (const [options, air] of AIR) {
      // A stem crossing the bar at x 120, and another family's bar only 7.5 px above (the
      // layout keeps lanes further apart; a hand-made window here).
      const above = connector('u', { bar: h(92.5, 60, 200) })
      const { solid } = wirePaths(
        layoutOf([bar, through, above], options),
        options.jump,
        options.bridge,
      )
      // The bar's own bridge (the bar above hops the stem too).
      const hop = arcs(solid).filter((a) => a.y > 95)
      expect(hop).toHaveLength(2)
      const [foot, end] = [hop[0]!.x - hop[0]!.rx, hop[1]!.x]
      // Clear air between each foot's stroke and the stem's.
      expect(120 - 0.75 - (foot + 0.75)).toBeGreaterThanOrEqual(air)
      expect(end - 0.75 - (120 + 0.75)).toBeGreaterThanOrEqual(air)
      // Misaka 19474: the top keeps the bridge air under the line above, even its 2 px dots.
      expect(hop[0]!.y - 1 - (92.5 + 1)).toBeGreaterThanOrEqual(bridgeAir(options) - 1e-5)
      expect(hop[0]!.ry).toBeLessThanOrEqual(options.jump)
      expect(hop[0]!.ry).toBeGreaterThan(0)
    }
  })

  it('keeps a bridge its full height under a lane a whole lane step above', () => {
    for (const [options] of AIR) {
      // The layout's least lane step: the bridge, 2 px of strokes and the air.
      const step = options.jump + 2 + bridgeAir(options)
      const above = connector('u', { bar: h(100 - step, 60, 200) })
      const { solid } = wirePaths(
        layoutOf([bar, through, above], options),
        options.jump,
        options.bridge,
      )
      const hop = arcs(solid).filter((a) => a.y > 100 - step + 1)
      expect(hop.map((a) => a.ry)).toEqual([options.jump, options.jump])
    }
  })

  it('spans both strands of a double line in one bridge, standing clear of each', () => {
    for (const [options, air] of AIR) {
      const off = doubleOffset(options.jump)
      const adopted = connector('a', {
        bar: h(60, 100, 120),
        drops: [{ key: 'k', segment: { ...v(120, 60, 150), double: true } }],
      })
      const { solid } = wirePaths(layoutOf([bar, adopted], options), options.jump, options.bridge)
      const hop = arcs(solid)
      expect(hop).toHaveLength(2)
      const [foot, end] = [hop[0]!.x - hop[0]!.rx, hop[1]!.x]
      expect(120 - off - 0.75 - (foot + 0.75)).toBeGreaterThanOrEqual(air)
      expect(end - 0.75 - (120 + off + 0.75)).toBeGreaterThanOrEqual(air)
    }
  })

  it('narrows a bridge beside a junction to the room there, rather than to the old radius', () => {
    // A drop leaves the bar 7 px right of the crossing: room for 6.5 px (half a pixel to spare).
    const near = connector('n', { drops: [{ key: 'j', segment: v(127, 100, 150) }] })
    const { solid } = wirePaths(layoutOf([bar, through, near]), 5, 8)
    const hop = arcs(solid)
    expect(hop).toHaveLength(2)
    expect(hop.map((a) => [a.rx, a.ry])).toEqual([
      [6.5, 5],
      [6.5, 5],
    ])
    expect(hop[1]!.x).toBe(126.5)
  })

  it('keeps every bridge of the fixture trees: a bridge near a junction narrows instead', () => {
    const fixtures = import.meta.glob<{ default: TreeInput }>('../fixtures/*.json', { eager: true })
    expect(Object.keys(fixtures).length).toBeGreaterThan(10)
    let narrowed = 0
    for (const [file, { default: tree }] of Object.entries(fixtures)) {
      for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT, MINI_LAYOUT])
        for (const newerOnTop of [false, true]) {
          const layout = layoutTree(tree, options, { newerOnTop })
          const off = doubleOffset(options.jump)
          // The crossings standing under a bridge, with bridges as narrow as they are high.
          const bridged = (wide: number) => {
            const hop = arcs(Object.values(wirePaths(layout, options.jump, wide)).join(''))
            const spans = [] as { from: number; to: number; y: number }[]
            for (let i = 0; i + 1 < hop.length; i += 2)
              spans.push({ from: hop[i]!.x - hop[i]!.rx, to: hop[i + 1]!.x, y: hop[i + 1]!.y })
            narrowed += hop.filter((a) => a.rx > options.jump && a.rx < wide).length / 2
            return lineCrossings(layout).filter((c) =>
              spans.some((b) => Math.abs(b.y - c.y) <= off + 0.01 && b.from < c.x && b.to > c.x),
            ).length
          }
          expect(bridged(options.bridge), `${file} ${options.nodeW} ${newerOnTop}`).toBe(
            bridged(options.jump),
          )
        }
    }
    // Most bridges have the room; a few beside a junction narrow (crowded fuzz trees).
    expect(narrowed).toBeGreaterThan(0)
  })

  it('keeps junctions plain: a T, a corner and a drop from its own bar', () => {
    const t = connector('t', { stem: v(150, 40, 100) }) // ends on the bar
    const corner = connector('c', {
      links: [{ key: 'x', segments: [h(100, 300, 400, true), v(400, 100, 160, true)] }],
    })
    const layout = layoutOf([bar, t, corner])
    expect(lineCrossings(layout)).toEqual([])
    const { solid, dashed } = wirePaths(layout, 5, 8)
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
    const { solid, dashed } = wirePaths(layout, 5, 8)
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
    const { solid, dashed } = wirePaths(layoutOf([link, stem]), 5, 8)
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
    const paths = wirePaths(layoutOf([link, step, stem]), 5, 8)
    expect(arcs(paths.quiet)).toHaveLength(2)
    expect(paths.quiet).toContain('V150')
    expect(paths.quietDashed).toBe('M300 90H400M400 90V150')
    expect(paths.solid).toBe('M60 20V120')
    expect(paths.dashed).toBe('')
  })

  it('draws a double line as two strands that both hop where its centre line crosses', () => {
    for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const r = options.jump
      const off = doubleOffset(r)
      // A married couple's line at y 100, a stem passing through it.
      const couple = connector('m', { join: { ...h(100, 0, 300), double: true } })
      const { solid } = wirePaths(layoutOf([couple, through], options), r, options.bridge)
      const hop = arcs(solid)
      expect(hop).toHaveLength(4)
      expect(hop.map((a) => a.y)).toEqual([100 - off - r, 100 - off, 100 + off - r, 100 + off])
      expect(solid).toContain(`M0 ${100 - off}`)
      expect(solid).toContain(`M0 ${100 + off}`)
      // The strands stand apart: a gap between them wider than a stroke.
      expect(off * 2 - 1.5).toBeGreaterThan(1.5)
    }
  })

  it("keeps a double line's strands visibly apart: 4 px clear on the main tree, 3.5 px in the phone's mini diagram", () => {
    // Stroke widths as drawn: 1.5 px on the canvas (TreeDrawing `.fam-tree__wires`).
    const stroke = 1.5
    for (const [options, clear] of [
      [DESKTOP_LAYOUT, 4],
      [COMPACT_LAYOUT, 4],
      [MINI_DESKTOP_LAYOUT, 4],
      [MINI_LAYOUT, 3.5],
    ] as const) {
      const couple = connector('m', { join: { ...h(100, 0, 20), double: true } })
      const { solid } = wirePaths(layoutOf([couple], options), options.jump, options.bridge)
      const ys = [...solid.matchAll(/M[\d.-]+ ([\d.-]+)H/g)].map((m) => Number(m[1]))
      expect(ys).toHaveLength(2)
      expect(Math.abs(ys[1]! - ys[0]!) - stroke).toBeGreaterThanOrEqual(clear)
    }
  })

  it("leaves a married couple's other strand straight where the stem leaves: no arc beside the junction", () => {
    const tree = blood as unknown as TreeInput
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const off = doubleOffset(DESKTOP_LAYOUT.jump)
      const paths = Object.values(
        wirePaths(layout, DESKTOP_LAYOUT.jump, DESKTOP_LAYOUT.bridge),
      ).join('')
      const married = layout.connectors.filter((c) => c.join?.double && c.stem)
      expect(married.length).toBeGreaterThan(3)
      for (const { join, stem } of married) {
        const toward = Math.sign(stem!.y2 - stem!.y1)
        const [left, right] = [Math.min(join!.x1, join!.x2), Math.max(join!.x1, join!.x2)]
        // The strand facing the stem takes it; the far one runs plain from end to end.
        expect(paths).toContain(`M${stem!.x1} ${stem!.y1 + toward * off}V${stem!.y2}`)
        expect(paths).toContain(`M${left} ${join!.y1 - toward * off}H${right}`)
        // Neither strand bends into a hop where the stem leaves.
        const hops = arcs(paths).filter((a) => Math.abs(a.x - stem!.x1) <= 2 * DESKTOP_LAYOUT.jump)
        expect(hops.filter((a) => Math.abs(a.y - join!.y1) <= off + DESKTOP_LAYOUT.jump)).toEqual(
          [],
        )
      }
    }
  })

  it("starts a married couple's stem on the strand facing the children, not in the gap", () => {
    for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const r = options.jump
      const off = doubleOffset(r)
      const married = { ...h(100, 0, 300), double: true }
      // Children below, and above (newer generations on top).
      const below = wirePaths(
        layoutOf([connector('m', { join: married, stem: v(150, 100, 160) })], options),
        r,
        options.bridge,
      )
      expect(below.solid).toContain(`M150 ${100 + off}V160`)
      const above = wirePaths(
        layoutOf([connector('m', { join: married, stem: v(150, 100, 40) })], options),
        r,
        options.bridge,
      )
      expect(above.solid).toContain(`M150 ${100 - off}V40`)
      // The same stem given from its bar end.
      const reversed = wirePaths(
        layoutOf([connector('m', { join: married, stem: v(150, 160, 100) })], options),
        r,
        options.bridge,
      )
      expect(reversed.solid).toContain(`M150 160V${100 + off}`)
      // Partners' single line, beside the married couple in the same row: the stem meets it.
      const partners = wirePaths(
        layoutOf(
          [
            connector('m', { join: married }),
            connector('p', { join: h(100, 400, 600), stem: v(500, 100, 160) }),
          ],
          options,
        ),
        r,
        options.bridge,
      )
      expect(partners.solid).toContain('M500 100V160')
    }
  })

  it('never starts a stem between the strands in a laid-out tree, either way up', () => {
    const tree = blood as unknown as TreeInput
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const off = doubleOffset(DESKTOP_LAYOUT.jump)
      const paths = Object.values(
        wirePaths(layout, DESKTOP_LAYOUT.jump, DESKTOP_LAYOUT.bridge),
      ).join('')
      const married = layout.connectors.filter((c) => c.join?.double && c.stem)
      expect(married.length).toBeGreaterThan(3)
      for (const { join, stem } of married) {
        const toward = Math.sign(stem!.y2 - stem!.y1)
        expect(stem!.y1).toBe(join!.y1)
        expect(paths).toContain(`M${stem!.x1} ${stem!.y1 + toward * off}V${stem!.y2}`)
        expect(paths).not.toContain(`M${stem!.x1} ${stem!.y1}V`)
      }
    }
  })

  it("hops a bar over both strands of an adopted child's double drop", () => {
    for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const r = options.jump
      const off = doubleOffset(r)
      // The double drop at x 120 runs from its own bar (y 60) through another family's bar.
      const adopted = connector('a', {
        bar: h(60, 100, 120),
        drops: [{ key: 'k', segment: { ...v(120, 60, 150), double: true } }],
      })
      const layout = layoutOf([bar, adopted], options)
      expect(lineCrossings(layout).map((c) => c.x)).toEqual([120])
      const { solid } = wirePaths(layout, r, options.bridge)
      const hop = arcs(solid)
      expect(hop).toHaveLength(2)
      // One bridge, wide enough for both strands: each foot stands clear of its strand by more
      // than a 1.5 px gap beyond the two 1.5 px strokes, so the hop never reads as joined to it.
      const reach = off + 0.75 + 1.5 + 0.75
      expect(hop[0]!.x - hop[0]!.rx).toBeLessThanOrEqual(120 - reach)
      expect(hop[1]!.x).toBeGreaterThanOrEqual(120 + reach)
      // Two strands, joined across their top where they leave their bar.
      expect(solid).toContain(`M${120 - off} 60H${120 + off}`)
      expect(solid).toContain(`M${120 - off} 60V150`)
      expect(solid).toContain(`M${120 + off} 60V150`)
    }
  })

  it('bridges crossings closer than two radii with one hop', () => {
    const near = [
      connector('b1', { stem: v(120, 40, 140) }),
      connector('b2', { stem: v(126, 40, 140) }),
    ]
    const { solid } = wirePaths(layoutOf([bar, ...near]), 5, 8)
    const hop = arcs(solid)
    expect(hop).toHaveLength(2)
    expect(hop[0]!.x).toBe(120)
    expect(hop[1]!.x).toBe(134)
    expect(solid).toContain('H126')
  })

  it('bulges toward the top of the screen with newer generations on top too', () => {
    const tree = blood as unknown as TreeInput
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const crossings = lineCrossings(layout)
      expect(crossings.length).toBeGreaterThan(0)
      const { solid, dashed } = wirePaths(layout, DESKTOP_LAYOUT.jump, DESKTOP_LAYOUT.bridge)
      const tops = arcs(solid + dashed).filter((_, i) => i % 2 === 0)
      expect(tops).toHaveLength(crossings.length)
      for (const top of tops) {
        const crossing = crossings.find((c) => c.x === top.x)!
        expect(top.y).toBe(crossing.y - DESKTOP_LAYOUT.jump)
      }
    }
  })
})
