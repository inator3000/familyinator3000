/**
 * Automatic layout of a `/api/tree` window: node rectangles, couple joins, family
 * stems with their children bars, ghost slots, "+N" pills and the canvas bounds.
 *
 * One row per generation. The focus's block (the focus with its partners) is the
 * core; descendants hang below it as a tidy tree, and every person of a block who
 * has parents in the window gets a pedigree frame above, packed so ancestor lines
 * never cross. Each person is drawn once: a second place gets a reference node.
 * Pure: the same input gives the same layout. With `newerOnTop` the rows are mirrored
 * afterwards (descendants above), so both orientations share one layout.
 */

export { bridgeAir, WIRE_WIDTH } from './treeLayout/lanes'
export {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  MINI_DESKTOP_LAYOUT,
  MINI_LAYOUT,
  type TreeLayoutOptions,
} from './treeLayout/options'
export { marriageText, yearOf } from './treeLayout/placement'
export {
  type PlacedNode,
  type Segment,
  type TreeInput,
  type TreeInputFamily,
  type TreeLayout,
} from './treeLayout/types'
import { finish } from './treeLayout/connectors'
import { DESKTOP_LAYOUT, type TreeLayoutOptions } from './treeLayout/options'
import { Layout } from './treeLayout/placement'
import { type Segment, type TreeInput, type TreeLayout } from './treeLayout/types'

function emptyLayout(options: TreeLayoutOptions): TreeLayout {
  return {
    nodes: [],
    connectors: [],
    labels: [],
    bounds: { minX: 0, minY: 0, maxX: 0, maxY: 0 },
    personNode: new Map(),
    downMarked: new Set(),
    ghostless: new Set(),
    newerOnTop: false,
    options,
  }
}

export function layoutTree(
  tree: TreeInput,
  options: TreeLayoutOptions = DESKTOP_LAYOUT,
  { newerOnTop = false }: { newerOnTop?: boolean } = {},
): TreeLayout {
  const classic = layoutClassic(tree, options)
  return newerOnTop ? mirrorRows(classic) : classic
}

/** Newer generations on top: every height mirrored about the focus row, so generation g is
 * drawn where -g was. Boxes keep their size and order in a row, so every invariant of the
 * classic layout holds with "above" and "below" swapped: bars stay in their gaps, children
 * hang from them (upwards), ghost slots sit below their person and "+N" pills above. */
function mirrorRows(layout: TreeLayout): TreeLayout {
  const flip = (y: number) => layout.options.nodeH - y
  const segment = (s: Segment): Segment => ({ ...s, y1: flip(s.y1), y2: flip(s.y2) })
  const nodes = layout.nodes.map((node) => ({ ...node, y: flip(node.y) - node.h }))
  const byKey = new Map(nodes.map((node) => [node.key, node]))
  const personNode = new Map(
    [...layout.personNode].map(([id, node]) => [id, byKey.get(node.key) ?? node]),
  )
  return {
    ...layout,
    nodes,
    personNode,
    connectors: layout.connectors.map((c) => ({
      ...c,
      join: c.join && segment(c.join),
      stem: c.stem && segment(c.stem),
      bar: c.bar && segment(c.bar),
      drops: c.drops.map((drop) => ({ key: drop.key, segment: segment(drop.segment) })),
      links: c.links.map((link) => ({ key: link.key, segments: link.segments.map(segment) })),
    })),
    labels: layout.labels.map((label) => ({ ...label, y: flip(label.y), above: true })),
    bounds: { ...layout.bounds, minY: flip(layout.bounds.maxY), maxY: flip(layout.bounds.minY) },
    newerOnTop: true,
  }
}

function layoutClassic(tree: TreeInput, options: TreeLayoutOptions): TreeLayout {
  const focus = tree.focus_id
  if (!focus || !tree.people.some((person) => person.id === focus)) return emptyLayout(options)
  // A ghost slot whose line would cross another family's children bar is left out, and the
  // window laid out again (rare: people in several families on both sides of a block).
  const unghosted = new Set<string>()
  for (let attempt = 0; ; attempt++) {
    const layout = new Layout(tree, options, unghosted)
    const { core, chain } = layout.start(focus)
    layout.claimLines(chain, `p:${focus}`)
    layout.ascend(core, chain, `p:${focus}`, true)
    layout.placeLoose(core)
    layout.placeOrphans(core)
    const result = finish(layout, core, tree, options)
    const crossed = crossedGhosts(result, layout.ghostFamilies)
    if (!crossed.length || attempt === 3) return result
    for (const id of crossed) unghosted.add(id)
  }
}

/** The people whose ghost slot's line (a ghost standing for both parents, or the stem between
 * a single parent and the ghost of the other) crosses another family's solid children bar. */
function crossedGhosts(layout: TreeLayout, ghostFamilies: Map<string, string[]>): string[] {
  const crossed = new Set<string>()
  const bars = layout.connectors.filter((c) => c.bar)
  for (const c of layout.connectors) {
    const people = ghostFamilies.get(c.familyId)
    if (!people) continue
    const lines = [...(c.stem && !c.stem.dashed ? [c.stem] : []), ...c.drops.map((d) => d.segment)]
    const crosses = bars.some(
      (other) =>
        other !== c &&
        lines.some((line) => {
          const bar = other.bar!
          const [top, bottom] = [Math.min(line.y1, line.y2), Math.max(line.y1, line.y2)]
          return (
            line.x1 > bar.x1 + 0.5 &&
            line.x1 < bar.x2 - 0.5 &&
            bar.y1 > top + 0.5 &&
            bar.y1 < bottom - 0.5
          )
        }),
    )
    if (crosses) for (const id of people) crossed.add(id)
  }
  return [...crossed]
}
