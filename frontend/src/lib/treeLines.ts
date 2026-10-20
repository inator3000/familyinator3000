/**
 * The tree's connector lines as SVG paths, with line jumps: where a vertical line crosses a
 * horizontal one away from a junction (not a T, a corner or a drop from its own bar), the
 * horizontal line hops over it with a small arc bulging toward the top of the screen, so two
 * lines that only cross never read as joined. Pure geometry on a laid-out tree.
 */
import type { Segment, TreeLayout } from './treeLayout'

/** How far from a line's ends and from each other two lines must be to count as crossing. */
const EPS = 0.5

export interface Crossing {
  /** The horizontal line that hops. */
  horizontal: Segment
  /** The vertical line it hops over. */
  vertical: Segment
  x: number
  y: number
}

function lines(layout: TreeLayout): Segment[] {
  return layout.connectors.flatMap((c) => [
    ...(c.join ? [c.join] : []),
    ...(c.stem ? [c.stem] : []),
    ...(c.bar ? [c.bar] : []),
    ...c.drops.map((d) => d.segment),
    ...c.links.flatMap((l) => l.segments),
  ])
}

const isVertical = (s: Segment) => s.x1 === s.x2 && s.y1 !== s.y2
const isHorizontal = (s: Segment) => s.y1 === s.y2 && s.x1 !== s.x2

/** Every place where a vertical line passes through the inside of a horizontal one. */
export function lineCrossings(layout: TreeLayout): Crossing[] {
  const all = lines(layout)
  const verticals = all.filter(isVertical)
  const found: Crossing[] = []
  for (const h of all.filter(isHorizontal)) {
    const [left, right] = [Math.min(h.x1, h.x2), Math.max(h.x1, h.x2)]
    for (const v of verticals) {
      const [top, bottom] = [Math.min(v.y1, v.y2), Math.max(v.y1, v.y2)]
      if (v.x1 > left + EPS && v.x1 < right - EPS && h.y1 > top + EPS && h.y1 < bottom - EPS) {
        found.push({ horizontal: h, vertical: v, x: v.x1, y: h.y1 })
      }
    }
  }
  return found
}

/** One horizontal line left to right, hopping at `xs`: hops closer than two radii share one
 * bridge; a hop near an end narrows so the line still starts and ends where it did. */
function hopping(h: Segment, xs: number[], radius: number): string {
  const [left, right] = [Math.min(h.x1, h.x2), Math.max(h.x1, h.x2)]
  const y = h.y1
  const bridges: [number, number][] = []
  for (const x of [...new Set(xs)].sort((a, b) => a - b)) {
    const last = bridges[bridges.length - 1]
    if (last && x - radius <= last[1] + radius) last[1] = x
    else bridges.push([x, x])
  }
  let d = `M${left} ${y}`
  for (const [from, to] of bridges) {
    const up = Math.min(radius, from - left)
    const down = Math.min(radius, right - to)
    d += `H${from - up}A${up} ${radius} 0 0 1 ${from} ${y - radius}`
    if (to > from) d += `H${to}`
    d += `A${down} ${radius} 0 0 1 ${to + down} ${y}`
  }
  return `${d}H${right}`
}

/** The solid and the dashed lines of a layout as SVG path data, with jumps of `radius`. */
export function wirePaths(layout: TreeLayout, radius: number): { solid: string; dashed: string } {
  const hops = new Map<Segment, number[]>()
  for (const crossing of lineCrossings(layout)) {
    const list = hops.get(crossing.horizontal)
    if (list) list.push(crossing.x)
    else hops.set(crossing.horizontal, [crossing.x])
  }
  const solid: string[] = []
  const dashed: string[] = []
  for (const s of lines(layout)) {
    const xs = hops.get(s)
    const d = xs
      ? hopping(s, xs, radius)
      : s.x1 === s.x2
        ? `M${s.x1} ${s.y1}V${s.y2}`
        : `M${s.x1} ${s.y1}H${s.x2}`
    ;(s.dashed ? dashed : solid).push(d)
  }
  return { solid: solid.join(''), dashed: dashed.join('') }
}
