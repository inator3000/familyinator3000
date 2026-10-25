/** Lanes in a gap between two rows, and the air a bridge keeps under the lane above. */

import { type TreeLayoutOptions } from './options'
import { push } from './placement'
import { type FamilyConnector, type MarriageLabel, type PlacedNode } from './types'

/** The widest wire: the quiet lines' dots are 2 px (the others 1.5). */
export const WIRE_WIDTH = 2

/** Clear air between a bridge's top and the line above it (Misaka 19474): 4 px on the desktop
 * tree at zoom 1, proportionally less on a phone and in the family card. */
export const bridgeAir = (o: TreeLayoutOptions) => o.gapY / 14

/** The least step between two parallel lanes of a gap: a bridge `jump` high on the lower one
 * keeps `bridgeAir` under the upper one, stroke widths included. */
const laneStep = (o: TreeLayoutOptions) => o.jump + WIRE_WIDTH + bridgeAir(o)

/** A family's horizontal line (its bar, or a dashed link to a child drawn elsewhere) waiting
 * for its lane in the gap below the parents' row. */
export interface PendingBar {
  connector: FamilyConnector
  x1: number
  x2: number
  row: number
  kind: 'bar' | 'link'
  /** link: a dashed path to a child drawn under another family, else a plain one. */
  dashed?: boolean
  quiet?: boolean
  /** link: to an adopted or foster child, its drop to the child is double. */
  double?: boolean
  key?: string
  childX?: number
  childTop?: number
  stemX: number
}

/** What a family's lines occupy in one gap, for stacking the lanes. */
interface LaneShape {
  x1: number
  x2: number
  /** The solid lines along the lane: the children bar, and plain lines to children drawn
   * beside their partners elsewhere. */
  bars: [number, number][]
  /** The stem, when it is solid (the family draws children here). */
  stem: number | null
  /** The solid lines down to the children. */
  drops: number[]
}

function laneShape(group: PendingBar[], [x1, x2]: [number, number]): LaneShape {
  const solid = group.find((bar) => bar.kind === 'bar')
  const plain = group.filter((bar) => bar.kind === 'link' && !bar.dashed)
  return {
    x1,
    x2,
    bars: [...(solid ? [solid] : []), ...plain]
      .filter((bar) => bar.x2 - bar.x1 > 0.01)
      .map((bar) => [bar.x1, bar.x2]),
    stem: solid || plain.length ? group[0]!.stemX : null,
    drops: [
      ...(solid ? solid.connector.drops.map((drop) => drop.segment.x1) : []),
      ...plain.map((bar) => bar.childX!),
    ],
  }
}

const under = (x: number, bars: [number, number][]) =>
  bars.some((bar) => x > bar[0] + 0.5 && x < bar[1] - 0.5)

/** Lines crossed when `upper`'s lines run above `lower`'s: `lower`'s stem comes down through
 * `upper`'s bar, `upper`'s drops go down through `lower`'s. */
function laneCost(upper: LaneShape, lower: LaneShape): number {
  const stem = lower.stem !== null && under(lower.stem, upper.bars) ? 1 : 0
  return stem + upper.drops.filter((x) => under(x, lower.bars)).length
}

/** Lane indices (0 = highest) for the families of one gap, in left-to-right order: families
 * whose lines overlap are stacked in the cheaper order, the rest left one above; a cycle of
 * preferences is broken at the leftmost family. */
function stackLanes(shapes: LaneShape[]): number[] {
  const n = shapes.length
  const overlaps = (a: LaneShape, b: LaneShape) => !(a.x2 < b.x1 - 6 || b.x2 < a.x1 - 6)
  const above: boolean[][] = shapes.map(() => new Array<boolean>(n).fill(false))
  const indegree = new Array<number>(n).fill(0)
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (!overlaps(shapes[i]!, shapes[j]!)) continue
      const iAbove = laneCost(shapes[i]!, shapes[j]!)
      const jAbove = laneCost(shapes[j]!, shapes[i]!)
      if (iAbove === jAbove) continue
      const [a, b] = iAbove < jAbove ? [i, j] : [j, i]
      above[a]![b] = true
      indegree[b]!++
    }
  }
  const order: number[] = []
  const done = new Array<boolean>(n).fill(false)
  while (order.length < n) {
    let next = indegree.findIndex((d, i) => !done[i] && d === 0)
    if (next < 0) next = done.indexOf(false)
    done[next] = true
    order.push(next)
    for (let j = 0; j < n; j++) if (above[next]![j] && !done[j]) indegree[j]!--
  }
  // In that order, each family takes the highest lane below the families it must run under
  // that no overlapping family holds yet.
  const lanes = new Array<number>(n).fill(0)
  order.forEach((i, k) => {
    const earlier = order.slice(0, k).filter((j) => overlaps(shapes[i]!, shapes[j]!))
    let lane = Math.max(0, ...earlier.filter((j) => above[j]![i]).map((j) => lanes[j]! + 1))
    while (earlier.some((j) => lanes[j] === lane)) lane++
    lanes[i] = lane
  })
  return lanes
}

/** Lanes per gap: a family's bar and its dashed links share one lane; families whose lines
 * overlap get different lanes, stacked in the order that crosses fewest lines (a family
 * whose stem stands under another's bar goes above it, a family whose children sit under
 * another's bar goes below it). Lanes keep `laneStep` apart (Misaka 19474: a bridge nearly
 * touched the lane above), from the middle of the gap down; more lanes spread between the
 * marriage labels and the children's row, and where even that is too tight the gap grows:
 * the rows beyond it move away from the focus row, so a bar never leaves its gap. */
export function placeLanes(
  pending: PendingBar[],
  nodes: PlacedNode[],
  connectors: FamilyConnector[],
  labels: MarriageLabel[],
  o: TreeLayoutOptions,
): void {
  const rowTop = (row: number) => row * (o.nodeH + o.gapY)
  const byRow = new Map<number, PendingBar[][]>()
  const perFamily = new Map<FamilyConnector, PendingBar[]>()
  for (const bar of pending) {
    const list = perFamily.get(bar.connector)
    if (list) list.push(bar)
    else {
      perFamily.set(bar.connector, [bar])
      push(byRow, bar.row, perFamily.get(bar.connector)!)
    }
  }
  // Within a gap, from its parents' row: the middle, the highest lane (just under the marriage
  // labels) and the lowest, far enough above the children's row that a bridge on it keeps its
  // air under their cards too when newer generations are on top (the rows mirrored).
  const step = laneStep(o)
  const mid = o.nodeH + o.gapY / 2
  const highest = Math.min(mid, o.nodeH + Math.round(o.gapY * 0.36))
  const lowest =
    o.nodeH + o.gapY - Math.max(5, Math.round(o.gapY / 9), o.jump + WIRE_WIDTH / 2 + bridgeAir(o))
  const gaps = [...byRow].map(([row, groups]) => {
    const span = (group: PendingBar[]) => [
      Math.min(...group.map((bar) => bar.x1)),
      Math.max(...group.map((bar) => bar.x2)),
    ]
    groups.sort((a, b) => span(a)[0]! - span(b)[0]! || span(a)[1]! - span(b)[1]!)
    // A family whose one child stands straight under its stem draws no line across the gap:
    // it takes no lane (-1), and its stem meets the drop below every drawn lane.
    const drawn = (group: PendingBar[]) => group.some((bar) => bar.x2 - bar.x1 > 0.01)
    const stacked = stackLanes(
      groups.filter(drawn).map((group) => laneShape(group, span(group) as [number, number])),
    )
    let next = 0
    const lanes = groups.map((group) => (drawn(group) ? stacked[next++]! : -1))
    const count = Math.max(0, ...lanes) + 1
    const spread = count > 1 ? (lowest - highest) / (count - 1) : 0
    // Whole pixels, so that cards keep sharp edges.
    const grow = Math.ceil(Math.max(0, highest + (count - 1) * step - lowest) - 1e-6)
    const drawnY = (lane: number) =>
      mid + (count - 1) * step <= lowest
        ? mid + lane * step
        : highest + lane * Math.max(step, spread)
    const laneY = (lane: number) =>
      lane >= 0
        ? drawnY(lane)
        : stacked.length
          ? (drawnY(count - 1) + o.nodeH + o.gapY + grow) / 2
          : mid
    return { row, groups, lanes, laneY, grow }
  })
  const grown = gaps.filter((gap) => gap.grow > 0)
  // How far a row moves: by every grown gap between it and the focus row (row 0).
  const shift = (row: number) =>
    grown.reduce(
      (sum, gap) =>
        sum +
        (gap.row >= 0 && gap.row < row ? gap.grow : gap.row < 0 && gap.row >= row ? -gap.grow : 0),
      0,
    )
  if (grown.length) {
    // So far every height lies in its row's band, from the row's top to the next row's.
    const band = (y: number) => y + shift(Math.floor(y / (o.nodeH + o.gapY)))
    for (const node of nodes) node.y += shift(node.row)
    for (const c of connectors) {
      for (const s of [c.join, c.stem]) if (s) [s.y1, s.y2] = [band(s.y1), band(s.y2)]
      for (const drop of c.drops) drop.segment.y2 = band(drop.segment.y2)
    }
    for (const label of labels) label.y = band(label.y)
    for (const bar of pending) if (bar.childTop !== undefined) bar.childTop = band(bar.childTop)
  }
  for (const { row, groups, lanes, laneY } of gaps) {
    const flat = groups.flatMap((group, g) => group.map((bar) => ({ bar, lane: lanes[g]! })))
    for (const { bar, lane } of flat) {
      const y = rowTop(row) + shift(row) + laneY(lane)
      const c = bar.connector
      if (bar.kind === 'bar') {
        c.bar = bar.x2 - bar.x1 > 0.01 ? { x1: bar.x1, y1: y, x2: bar.x2, y2: y } : null
        if (c.bar && bar.quiet) c.bar.quiet = true
        for (const drop of c.drops) drop.segment.y1 = y
        if (c.stem) c.stem.y2 = Math.max(c.stem.y2, y)
      } else {
        const style = { dashed: !!bar.dashed, ...(bar.quiet ? { quiet: true } : {}) }
        c.links.push({
          key: bar.key!,
          segments: [
            { x1: bar.stemX, y1: y, x2: bar.childX!, y2: y, ...style },
            {
              x1: bar.childX!,
              y1: y,
              x2: bar.childX!,
              y2: bar.childTop!,
              ...style,
              ...(bar.double ? { double: true } : {}),
            },
          ],
        })
        if (c.stem) c.stem.y2 = Math.max(c.stem.y2, y)
      }
    }
  }
}
