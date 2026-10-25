/** Shapes: rigid groups of boxes with a per-row contour, packed side by side. */

// ---------------------------------------------------------------------------
// Shapes: rigid groups of boxes with a per-row contour.

export interface Box {
  key: string
  row: number
  x: number
  w: number
}

export class Shape {
  boxes: Box[] = []
  private index = new Map<string, Box>()
  private rows: Map<number, [number, number]> | null = null

  add(box: Box) {
    this.boxes.push(box)
    this.index.set(box.key, box)
    this.rows = null
  }

  absorb(other: Shape, dx: number) {
    for (const box of other.boxes) this.add({ ...box, x: box.x + dx })
  }

  get(key: string): Box | undefined {
    return this.index.get(key)
  }

  drop(gone: (box: Box) => boolean) {
    const kept = this.boxes.filter((box) => !gone(box))
    if (kept.length === this.boxes.length) return
    this.boxes = kept
    this.index = new Map(kept.map((box) => [box.key, box]))
    this.rows = null
  }

  contour(): Map<number, [number, number]> {
    if (!this.rows) {
      const rows = new Map<number, [number, number]>()
      for (const box of this.boxes) {
        const span = rows.get(box.row)
        if (!span) rows.set(box.row, [box.x, box.x + box.w])
        else {
          span[0] = Math.min(span[0], box.x)
          span[1] = Math.max(span[1], box.x + box.w)
        }
      }
      this.rows = rows
    }
    return this.rows
  }
}

/** The smallest offset that puts `right` to the right of `left` with `gap` in every shared row. */
export function offsetRightOf(left: Shape, right: Shape, gap: number): number | null {
  const a = left.contour()
  let best: number | null = null
  for (const [row, [l]] of right.contour()) {
    const span = a.get(row)
    if (!span) continue
    const need = span[1] + gap - l
    best = best === null ? need : Math.max(best, need)
  }
  return best
}

/** Positions that keep the order and the gaps and stay as close as possible to `desired`
 * (least squares), then inside the optional per-shape bounds. */
export function placeInOrder(
  shapes: Shape[],
  desired: number[],
  gap: number,
  bounds: { lo?: number; hi?: number }[] = [],
): number[] {
  const separation: number[] = []
  const acc = new Shape()
  let previous = 0
  shapes.forEach((shape, i) => {
    if (i === 0) {
      acc.absorb(shape, 0)
      return
    }
    const need = offsetRightOf(acc, shape, gap)
    const position = Math.max(need ?? previous, previous)
    separation.push(position - previous)
    acc.absorb(shape, position)
    previous = position
  })
  // u_i = t_i - S_i must be non-decreasing: pool adjacent violators.
  const prefix: number[] = [0]
  for (const s of separation) prefix.push(prefix[prefix.length - 1]! + s)
  const pools: { sum: number; count: number }[] = []
  desired.forEach((d, i) => {
    pools.push({ sum: d - prefix[i]!, count: 1 })
    while (pools.length > 1) {
      const last = pools[pools.length - 1]!
      const before = pools[pools.length - 2]!
      if (before.sum / before.count <= last.sum / last.count) break
      before.sum += last.sum
      before.count += last.count
      pools.pop()
    }
  })
  const u: number[] = []
  for (const pool of pools) {
    for (let k = 0; k < pool.count; k++) u.push(pool.sum / pool.count)
  }
  // The bounds, as bounds on u: every shape after a bounded one is pushed at least as far, every
  // one before it at most as far. Where they cannot all hold, the lower one wins.
  const n = u.length
  const lower: number[] = []
  const upper: number[] = new Array<number>(n)
  for (let i = 0; i < n; i++) {
    const lo = (bounds[i]?.lo ?? Number.NEGATIVE_INFINITY) - prefix[i]!
    lower.push(Math.max(lo, i ? lower[i - 1]! : Number.NEGATIVE_INFINITY))
  }
  for (let i = n - 1; i >= 0; i--) {
    const hi = (bounds[i]?.hi ?? Number.POSITIVE_INFINITY) - prefix[i]!
    upper[i] = Math.min(hi, i < n - 1 ? upper[i + 1]! : Number.POSITIVE_INFINITY)
  }
  const result: number[] = []
  let floor = Number.NEGATIVE_INFINITY
  for (let i = 0; i < n; i++) {
    floor = Math.max(Math.min(u[i]!, upper[i]!), lower[i]!, floor)
    result.push(floor + prefix[i]!)
  }
  return result
}

/** Left-packed sequence of shapes. */
export function packRow(shapes: Shape[], gap: number): { shape: Shape; offsets: number[] } {
  const shape = new Shape()
  const offsets: number[] = []
  let previous = 0
  shapes.forEach((part, i) => {
    const need = i === 0 ? 0 : offsetRightOf(shape, part, gap)
    const position = i === 0 ? 0 : Math.max(need ?? previous, previous)
    shape.absorb(part, position)
    offsets.push(position)
    previous = position
  })
  return { shape, offsets }
}
