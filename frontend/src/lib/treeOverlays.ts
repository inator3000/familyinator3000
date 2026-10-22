/**
 * The tree page's overlays over the canvas: generation labels at the left edge (#42) and the
 * minimap (#41). Pure helpers over `layoutTree`'s nodes and bounds and the canvas's view
 * (`x`, `y` in screen pixels, `k` the zoom), so both overlays read the drawn tree as it is.
 */
import type { TreeLayout } from './treeLayout'

export interface View {
  x: number
  y: number
  k: number
}

/** A part of the canvas in screen pixels. */
export interface Rect {
  left: number
  top: number
  right: number
  bottom: number
}

// -- generation labels --------------------------------------------------------

/** 1st, 2nd, 3rd, 4th … 11th, 12th, 13th … 21st. */
function ordinal(n: number): string {
  const tens = n % 100
  if (tens >= 11 && tens <= 13) return `${n}th`
  return `${n}${['th', 'st', 'nd', 'rd'][n % 10] ?? 'th'}`
}

/** "great-" up to twice, an ordinal from three on: great-, great-great-, 3rd great-. */
function greats(count: number): string {
  if (count <= 0) return ''
  if (count <= 2) return 'great-'.repeat(count)
  return `${ordinal(count)} great-`
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

/**
 * The label of a generation row, counted from the focus (−1 the focus's parents, +1 their
 * children). The focus's own row reads "You" on the Home person's tree, else their given name.
 * A row also holds aunts, cousins and in-laws, so this names the generation, not a relation.
 */
export function generationLabel(generation: number, focus: { given: string; isHome: boolean }) {
  if (generation === 0) return focus.isHome ? 'You' : focus.given
  const steps = Math.abs(generation)
  const [one, two] = generation < 0 ? ['parents', 'grandparents'] : ['children', 'grandchildren']
  return capital(steps === 1 ? one : `${greats(steps - 2)}${two}`)
}

export interface GenerationRow {
  generation: number
  /** The row's vertical centre on the canvas (layout units). */
  centre: number
}

/** One entry per generation drawn as cards, top to bottom, from the layout as drawn (with
 * newer generations on top the rows are already mirrored). */
export function generationRows(
  layout: Pick<TreeLayout, 'nodes'>,
  generationOf: (personId: string) => number | undefined,
): GenerationRow[] {
  const rows = new Map<number, GenerationRow>()
  for (const node of layout.nodes) {
    if (node.kind !== 'person' || !node.personId) continue
    const generation = generationOf(node.personId)
    if (generation === undefined || rows.has(generation)) continue
    rows.set(generation, { generation, centre: node.y + node.h / 2 })
  }
  return [...rows.values()].sort((a, b) => a.centre - b.centre)
}

/**
 * The rows that keep a label when rows get close (zoomed far out): the focus row always,
 * then outwards from it every row at least `minGap` screen pixels from the last one kept.
 * Rows are `centre`-sorted; the gap is measured at zoom `k`.
 */
export function thinRows(rows: GenerationRow[], k: number, minGap: number): GenerationRow[] {
  if (!rows.length) return []
  let at = rows.findIndex((row) => row.generation === 0)
  if (at < 0) at = 0
  const kept = new Set<number>([at])
  for (const step of [-1, 1]) {
    let last = rows[at]!.centre
    for (let i = at + step; i >= 0 && i < rows.length; i += step) {
      if (Math.abs(rows[i]!.centre - last) * k < minGap) continue
      kept.add(i)
      last = rows[i]!.centre
    }
  }
  return rows.filter((_, i) => kept.has(i))
}

export interface PlacedLabel {
  generation: number
  text: string
  /** The label's vertical centre on screen. */
  y: number
  /** Screen pixels to the nearest kept neighbour's centre (the room a label has). */
  room: number
}

/**
 * The labels to draw: the kept rows whose label (`extent` tall, centred on the row) lies
 * wholly inside `top`…`bottom` on screen, so none sits under the toolbar or the bottom card.
 */
export function placeLabels(
  rows: GenerationRow[],
  view: View,
  {
    top,
    bottom,
    extent,
    minGap,
    label,
  }: {
    top: number
    bottom: number
    extent: number
    minGap: number
    label: (generation: number) => string
  },
): PlacedLabel[] {
  const kept = thinRows(rows, view.k, minGap)
  const ys = kept.map((row) => view.y + row.centre * view.k)
  const placed: PlacedLabel[] = []
  kept.forEach((row, i) => {
    const y = ys[i]!
    if (y - extent / 2 < top || y + extent / 2 > bottom) return
    const gaps = [ys[i - 1], ys[i + 1]].filter((v): v is number => v !== undefined)
    const room = gaps.length ? Math.min(...gaps.map((v) => Math.abs(v - y))) : Infinity
    placed.push({ generation: row.generation, text: label(row.generation), y, room })
  })
  return placed
}

/** A card on the canvas, in layout units. */
export interface Box {
  x: number
  y: number
  w: number
  h: number
}

/**
 * Whether a generation label (its box on screen) lies over any card drawn at `view`. Such a
 * label yields: it fades and takes no click, so the card's name under it reads (Misaka 18740:
 * after a manual zoom the row's leftmost card slid under its label). The label goes into
 * layout units once, so a frame costs one comparison per card.
 */
export function labelOverCard(label: Rect, cards: readonly Box[], view: View): boolean {
  const left = (label.left - view.x) / view.k
  const right = (label.right - view.x) / view.k
  const top = (label.top - view.y) / view.k
  const bottom = (label.bottom - view.y) / view.k
  return cards.some(
    (card) => card.x < right && card.x + card.w > left && card.y < bottom && card.y + card.h > top,
  )
}

// -- minimap --------------------------------------------------------------------

export interface MinimapScale {
  /** Minimap pixels per layout unit, across and down: they differ on a tree wider than
   * `MINIMAP_WIDEST` or narrower than `MINIMAP_NARROWEST`, which fills a box of that shape. */
  sx: number
  sy: number
  /** The minimap's drawn size. */
  w: number
  h: number
  /** The layout's bounds the minimap shows. */
  bounds: TreeLayout['bounds']
}

/** The widest and the narrowest box (width / height): a tree past either fills a box of that
 * shape, so a wide, shallow tree never shrinks to a strip and a deep line never to a sliver. */
const MINIMAP_WIDEST = 5 / 2
const MINIMAP_NARROWEST = 3 / 4

/**
 * The whole tree scaled into at most `maxW` × `maxH`. Between `MINIMAP_NARROWEST` and
 * `MINIMAP_WIDEST` it keeps its proportions; past them the box keeps that limit's shape and
 * the tree fills it, its rows (or columns) drawn taller (or wider) than they are.
 */
export function minimapScale(
  bounds: TreeLayout['bounds'],
  maxW: number,
  maxH: number,
): MinimapScale {
  const bw = Math.max(1, bounds.maxX - bounds.minX)
  const bh = Math.max(1, bounds.maxY - bounds.minY)
  const aspect = bw / bh
  let w: number
  let h: number
  if (aspect > MINIMAP_WIDEST) {
    w = maxW
    h = Math.min(maxH, maxW / MINIMAP_WIDEST)
  } else if (aspect < MINIMAP_NARROWEST) {
    h = maxH
    w = Math.min(maxW, maxH * MINIMAP_NARROWEST)
  } else {
    const s = Math.min(maxW / bw, maxH / bh)
    return { sx: s, sy: s, w: bw * s, h: bh * s, bounds }
  }
  return { sx: w / bw, sy: h / bh, w, h, bounds }
}

/** Whether the drawn tree is larger than `room` at zoom `k`: the minimap is only shown then. */
export function treeOverflows(bounds: TreeLayout['bounds'], k: number, room: Rect): boolean {
  return (
    (bounds.maxX - bounds.minX) * k > room.right - room.left + 0.5 ||
    (bounds.maxY - bounds.minY) * k > room.bottom - room.top + 0.5
  )
}

/** The visible part of the canvas (`visible`, screen pixels) as a frame on the minimap. It
 * may reach past the map; `drawnFrame` is the part to draw. */
export function viewFrame(view: View, visible: Rect, map: MinimapScale) {
  const { sx, sy, bounds } = map
  const toMap = (x: number, y: number) => ({
    x: ((x - view.x) / view.k - bounds.minX) * sx,
    y: ((y - view.y) / view.k - bounds.minY) * sy,
  })
  const a = toMap(visible.left, visible.top)
  const b = toMap(visible.right, visible.bottom)
  return { x: a.x, y: a.y, w: b.x - a.x, h: b.y - a.y }
}

/** The view that puts the minimap point (`mx`, `my`) at the centre of `visible`, same zoom. */
export function viewCentredOn(
  mx: number,
  my: number,
  view: View,
  visible: Rect,
  map: MinimapScale,
) {
  const wx = mx / map.sx + map.bounds.minX
  const wy = my / map.sy + map.bounds.minY
  return {
    k: view.k,
    x: (visible.left + visible.right) / 2 - wx * view.k,
    y: (visible.top + visible.bottom) / 2 - wy * view.k,
  }
}

/** The minimap's blocks as one SVG path (`M x y h w v h h -w z` per card), in map pixels. */
export function blocksPath(
  nodes: { x: number; y: number; w: number; h: number }[],
  map: MinimapScale,
): string {
  const { sx, sy, bounds } = map
  const r = (v: number) => Math.round(v * 10) / 10
  return nodes
    .map((node) => {
      const x = r((node.x - bounds.minX) * sx)
      const y = r((node.y - bounds.minY) * sy)
      const w = r(Math.max(1, node.w * sx))
      const h = r(Math.max(1, node.h * sy))
      return `M${x} ${y}h${w}v${h}h${-w}z`
    })
    .join('')
}

/** The drawn frame's least width and height in map pixels, like a scrollbar's thumb: a view
 * that is a small share of a wide tree still reads as a window, not as a line. */
const FRAME_MIN = 14

/**
 * The frame as drawn: clipped to the map and inset by half the stroke, so all four sides
 * show when the view is larger than the tree or panned past an edge. A side shorter than
 * `min` is drawn `min` long, centred on the whole frame's centre and kept inside the map.
 * Null when the view and the tree do not overlap. Only the drawing changes; clicks and
 * drags use the whole frame.
 */
export function drawnFrame(
  frame: { x: number; y: number; w: number; h: number },
  map: Pick<MinimapScale, 'w' | 'h'>,
  stroke: number,
  min = FRAME_MIN,
) {
  if (frame.x >= map.w || frame.x + frame.w <= 0 || frame.y >= map.h || frame.y + frame.h <= 0)
    return null
  const inset = stroke / 2
  const side = (from: number, size: number, room: number) => {
    const lo = Math.max(from, inset)
    const hi = Math.min(from + size, room - inset)
    if (hi - lo >= min) return { at: lo, length: hi - lo }
    const length = Math.min(min, room - stroke)
    const at = from + size / 2 - length / 2
    return { at: Math.max(inset, Math.min(at, room - inset - length)), length }
  }
  const x = side(frame.x, frame.w, map.w)
  const y = side(frame.y, frame.h, map.h)
  return { x: x.at, y: y.at, w: x.length, h: y.length }
}
