/**
 * Emphasis on the tree canvas: a set of people stays lit while every other card dims, and
 * optionally a chain of links between them is drawn over the wires. The path between two
 * people uses both; research mode lights the cards with gaps and their "add parents" ghosts.
 */
import type { TreePathLink } from '../api/contracts'
import type { Segment, TreeLayout } from './treeLayout'

export interface TreeEmphasis {
  /** The people whose cards stay lit. */
  lit: ReadonlySet<string>
  /** Links between consecutive people to draw over the wires; their family's lines. */
  links?: readonly Pick<TreePathLink, 'from_id' | 'to_id' | 'kind' | 'family_id'>[]
  /** People whose "add parents" ghost stays lit (the others dim with the cards). */
  ghosts?: ReadonlySet<string>
}

type Connector = TreeLayout['connectors'][number]

const near = (a: number, b: number) => Math.abs(a - b) < 0.75
const horizontal = (x1: number, x2: number, y: number): Segment => ({
  x1: Math.min(x1, x2),
  y1: y,
  x2: Math.max(x1, x2),
  y2: y,
})

/**
 * The wire segments that join consecutive people of a chain, following each link's family:
 * a partner link is the couple's line; a parent–child link runs from the parent along the
 * couple's line to the stem, down the stem, along the children's bar and down the child's
 * drop (or the path to a child drawn elsewhere). A link whose family or people are not drawn
 * together adds nothing.
 */
export function emphasisSegments(
  layout: TreeLayout,
  links: NonNullable<TreeEmphasis['links']>,
): Segment[] {
  const keysOf = new Map<string, Set<string>>()
  const nodesOf = new Map<string, TreeLayout['nodes']>()
  for (const node of layout.nodes) {
    if (!node.personId || (node.kind !== 'person' && node.kind !== 'ref')) continue
    if (!keysOf.has(node.personId)) {
      keysOf.set(node.personId, new Set())
      nodesOf.set(node.personId, [])
    }
    keysOf.get(node.personId)!.add(node.key)
    nodesOf.get(node.personId)!.push(node)
  }
  const byFamily = new Map<string, Connector[]>()
  for (const connector of layout.connectors) {
    const list = byFamily.get(connector.familyId)
    if (list) list.push(connector)
    else byFamily.set(connector.familyId, [connector])
  }

  /** The parent's part of a connector: half the couple's line, or nothing for a lone parent
   * whose stem leaves their own card. Null when the parent is not on this connector. */
  function parentPart(c: Connector, parentId: string): Segment[] | null {
    const stem = c.stem
    if (!stem) return null
    const nodes = nodesOf.get(parentId) ?? []
    if (c.join) {
      const { x1, x2, y1 } = c.join
      const touches = nodes.some(
        (n) => (near(n.x + n.w, x1) || near(n.x, x2)) && y1 > n.y && y1 < n.y + n.h,
      )
      if (!touches) return null
      const left = nodes.some((n) => near(n.x + n.w, x1) && y1 > n.y && y1 < n.y + n.h)
      return [horizontal(left ? x1 : stem.x1, left ? stem.x1 : x2, y1)]
    }
    return nodes.some((n) => near(n.x + n.w / 2, stem.x1)) ? [] : null
  }

  /** The child's part: the bar from the stem to their drop and the drop, or the path to them. */
  function childPart(c: Connector, childId: string): Segment[] | null {
    const keys = keysOf.get(childId)
    if (!keys || !c.stem) return null
    const drop = c.drops.find((d) => keys.has(d.key))
    if (drop) {
      const y = drop.segment.y1
      return [horizontal(c.stem.x1, drop.segment.x1, y), drop.segment]
    }
    const link = c.links.find((l) => keys.has(l.key))
    return link ? link.segments : null
  }

  const out: Segment[] = []
  for (const link of links) {
    const connectors = byFamily.get(link.family_id) ?? []
    if (link.kind === 'partner') {
      const keysA = nodesOf.get(link.from_id) ?? []
      const keysB = nodesOf.get(link.to_id) ?? []
      const join = connectors.find(
        (c) =>
          c.join &&
          [keysA, keysB].every((nodes) =>
            nodes.some(
              (n) =>
                (near(n.x + n.w, c.join!.x1) || near(n.x, c.join!.x2)) &&
                c.join!.y1 > n.y &&
                c.join!.y1 < n.y + n.h,
            ),
          ),
      )?.join
      if (join) out.push(join)
      continue
    }
    const [parent, child] =
      link.kind === 'child' ? [link.from_id, link.to_id] : [link.to_id, link.from_id]
    for (const c of connectors) {
      const up = parentPart(c, parent)
      const down = up && childPart(c, child)
      if (!up || !down) continue
      out.push(...up, c.stem!, ...down)
      break
    }
  }
  return out
}

/** Segments as SVG path data. */
export function segmentPath(segments: readonly Segment[]): string {
  return segments.map((s) => `M${s.x1} ${s.y1}L${s.x2} ${s.y2}`).join('')
}
