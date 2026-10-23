/**
 * The tree's connector lines as SVG paths, with line jumps: where a vertical line crosses a
 * horizontal one away from a junction (not a T, a corner or a drop from its own bar), the
 * horizontal line hops over it with a low arc bulging toward the top of the screen, so two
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

/** A bridge's two radii: `bridge` across, where the junctions leave room for it, and `jump`
 * high. */
interface Radii {
  bridge: number
  jump: number
}

/** Groups of crossings closer than two radii, each a bridge from its first to its last one. */
function grouped(xs: number[], radius: number): [number, number][] {
  const bridges: [number, number][] = []
  for (const x of xs) {
    const last = bridges[bridges.length - 1]
    if (last && x - radius <= last[1] + radius) last[1] = x
    else bridges.push([x, x])
  }
  return bridges
}

/** One horizontal line left to right, hopping at `xs`: hops closer than two radii share one
 * bridge. A bridge is half an ellipse, `bridge` wide on each side of its crossing so the
 * arc's feet stand clear of the line it jumps, and only `jump` high: the gap between
 * generations holds parallel lines and marriage labels a few pixels above. A bridge needs its
 * radius of plain line on both sides (from the line's ends and from `junctions`, where other
 * lines meet it); near a junction it narrows (to `jump` at the least), and with less room
 * still the crossing is drawn plain, so a junction is never bent into a hook. */
function hopping(h: Segment, xs: number[], { bridge, jump }: Radii, junctions: number[]): string {
  const [left, right] = [Math.min(h.x1, h.x2), Math.max(h.x1, h.x2)]
  const y = h.y1
  const stops = [left, right, ...junctions]
  const room = ([from, to]: [number, number], radius: number) =>
    stops.every((x) => x <= from - radius - EPS || x >= to + radius + EPS)
  const kept: [number, number, number][] = []
  const sorted = [...new Set(xs)].sort((a, b) => a - b)
  for (const [from, to] of grouped(sorted, bridge)) {
    let radius = bridge
    while (radius > jump && !room([from, to], radius)) radius = Math.max(jump, radius - 0.5)
    if (room([from, to], radius)) kept.push([from, to, radius])
    // Crossings that hop apart at `jump` keep their own bridges.
    else
      for (const part of grouped(
        sorted.filter((x) => x >= from && x <= to),
        jump,
      ))
        if (room(part, jump)) kept.push([...part, jump])
  }
  if (!kept.length) return `M${left} ${y}H${right}`
  let d = `M${left} ${y}`
  for (const [from, to, rx] of kept) {
    d += `H${from - rx}A${rx} ${jump} 0 0 1 ${from} ${y - jump}`
    if (to > from) d += `H${to}`
    d += `A${rx} ${jump} 0 0 1 ${to + rx} ${y}`
  }
  return `${d}H${right}`
}

/** How far each of a double line's two strands runs from its centre line: with the 1.5 px
 * stroke, a clear gap of about 5.5 / 4 / 3.5 px between the strands for jumps of 5 / 4 / 3
 * (a married couple's line is only a card gap long, and the stem leaves its middle). The
 * bridges have their own radius (`bridge`), so a roomier hop never widens this gap. */
export const doubleOffset = (radius: number) => Math.max(2.5, radius * 0.7)

/** A layout's lines as SVG path data, double lines spaced by `radius` (the layout's `jump`),
 * bridges `bridge` wide on each side and `radius` high, one path per style: solid and
 * dashed blood lines, and the quiet ones (not a blood line of the focus) plain or dashed.
 * A double line (a marriage, an adopted child's drop) is two strands either side of its
 * centre line, hopping where the centre line hops; a double drop's strands are joined across
 * its top, so they meet the bar or the stem they hang from. A line ending on a double line's
 * centre (a married couple's stem) starts at the strand facing it, not in the gap between. */
export function wirePaths(
  layout: TreeLayout,
  radius: number,
  bridge: number,
): { solid: string; dashed: string; quiet: string; quietDashed: string } {
  const offset = doubleOffset(radius)
  const hops = new Map<Segment, number[]>()
  for (const crossing of lineCrossings(layout)) {
    // A double vertical line is hopped over at both its strands, in one bridge.
    const xs = crossing.vertical.double ? [crossing.x - offset, crossing.x + offset] : [crossing.x]
    const list = hops.get(crossing.horizontal)
    if (list) list.push(...xs)
    else hops.set(crossing.horizontal, xs)
  }
  const all = lines(layout)
  // Where other lines meet a horizontal one: a vertical line ending on it.
  const junctionsOn = (h: Segment) =>
    all
      .filter(
        (v) => isVertical(v) && (Math.abs(v.y1 - h.y1) < 0.01 || Math.abs(v.y2 - h.y1) < 0.01),
      )
      .map((v) => v.x1)
  const paths = {
    solid: [] as string[],
    dashed: [] as string[],
    quiet: [] as string[],
    quietDashed: [] as string[],
  }
  const draw = (s: Segment, xs: number[] | undefined, junctions: () => number[]) =>
    xs
      ? hopping(s, xs, { bridge, jump: radius }, junctions())
      : s.x1 === s.x2
        ? `M${s.x1} ${s.y1}V${s.y2}`
        : `M${s.x1} ${s.y1}H${s.x2}`
  const doubles = all.filter((s) => s.double && isHorizontal(s))
  const onDouble = (x: number, y: number) =>
    doubles.some(
      (h) =>
        Math.abs(h.y1 - y) < 0.01 &&
        x > Math.min(h.x1, h.x2) + EPS &&
        x < Math.max(h.x1, h.x2) - EPS,
    )
  const trimmed = (s: Segment): Segment => {
    if (!isVertical(s)) return s
    const toward = Math.sign(s.y2 - s.y1)
    return {
      ...s,
      y1: onDouble(s.x1, s.y1) ? s.y1 + toward * offset : s.y1,
      y2: onDouble(s.x1, s.y2) ? s.y2 - toward * offset : s.y2,
    }
  }
  for (const s of all) {
    const xs = hops.get(s)
    let d: string
    if (!s.double) d = draw(trimmed(s), xs, () => junctionsOn(s))
    else if (s.x1 === s.x2) {
      d =
        `M${s.x1 - offset} ${s.y1}H${s.x1 + offset}` +
        draw({ ...s, x1: s.x1 - offset, x2: s.x1 - offset }, undefined, () => []) +
        draw({ ...s, x1: s.x1 + offset, x2: s.x1 + offset }, undefined, () => [])
    } else {
      d =
        draw({ ...s, y1: s.y1 - offset, y2: s.y1 - offset }, xs, () => junctionsOn(s)) +
        draw({ ...s, y1: s.y1 + offset, y2: s.y1 + offset }, xs, () => junctionsOn(s))
    }
    paths[s.quiet ? (s.dashed ? 'quietDashed' : 'quiet') : s.dashed ? 'dashed' : 'solid'].push(d)
  }
  return {
    solid: paths.solid.join(''),
    dashed: paths.dashed.join(''),
    quiet: paths.quiet.join(''),
    quietDashed: paths.quietDashed.join(''),
  }
}
