/** Coordinates and connectors: the placed shapes as nodes, couple joins, family stems,
 * children bars, links and marriage labels (`finish`). */

import { type PendingBar, placeLanes } from './lanes'
import { type TreeLayoutOptions } from './options'
import { childLine, Layout, marriageText, marriedLine } from './placement'
import { Shape } from './shapes'
import {
  type FamilyConnector,
  type MarriageLabel,
  type PlacedNode,
  type Segment,
  type TreeInput,
  type TreeLayout,
} from './types'

// ---------------------------------------------------------------------------
// Coordinates and connectors.

export function finish(
  layout: Layout,
  core: Shape,
  tree: TreeInput,
  o: TreeLayoutOptions,
): TreeLayout {
  const rowTop = (row: number) => row * (o.nodeH + o.gapY)
  const nodes: PlacedNode[] = []
  const byKey = new Map<string, PlacedNode>()
  const personNode = new Map<string, PlacedNode>()
  for (const box of core.boxes) {
    // Boxes nobody sees: the way between a couple pressed aside and its children's run, and
    // room kept for ancestors.
    if (/^[xy]:/.test(box.key)) continue
    const meta = layout.meta.get(box.key)!
    if (box.key.startsWith('a:')) {
      byKey.set(box.key, {
        key: box.key,
        kind: 'pill',
        personId: null,
        row: box.row,
        x: box.x,
        y: rowTop(box.row),
        w: 0,
        h: o.nodeH,
      })
      continue
    }
    const pill = meta.kind === 'pill'
    const node: PlacedNode = {
      key: box.key,
      kind: meta.kind,
      personId: meta.personId,
      row: box.row,
      x: box.x,
      y: rowTop(box.row),
      w: box.w,
      h: pill ? o.pillH : o.nodeH,
    }
    if (meta.kind === 'ghost') {
      node.familyId = meta.familyId ?? null
      node.missing = meta.missing
      if (meta.slot) node.slot = meta.slot
    }
    if (pill) node.hidden = meta.hidden
    if (meta.kind === 'person' && meta.personId) {
      node.line = layout.line.get(meta.personId) ?? 'side'
      personNode.set(meta.personId, node)
    }
    nodes.push(node)
    byKey.set(box.key, node)
  }

  const families = new Map(tree.families.map((family) => [family.id, family]))
  const personIds = new Set(tree.people.map((person) => person.id))
  const connectors: FamilyConnector[] = []
  const labels: MarriageLabel[] = []
  // Bars of one gap share lanes so two families' bars never overlap.
  const pending: PendingBar[] = []

  for (const draw of layout.draws.values()) {
    const parents = draw.parents.map((key) => byKey.get(key)).filter((n): n is PlacedNode => !!n)
    if (!parents.length) continue
    const ghosts = parents.filter((p) => p.kind === 'ghost').map((p) => p.personId!)
    if (ghosts.length) layout.ghostFamilies.set(draw.familyId, ghosts)
    const family = families.get(draw.familyId)
    const row = parents[0]!.row
    const top = rowTop(row)
    // Blood lines: to a child by birth of a partner who is the focus's blood relative (or, with
    // no partner known, to a blood relative).
    const partners = family
      ? [family.partner1_id, family.partner2_id].filter(
          (id): id is string => !!id && personIds.has(id),
        )
      : []
    const blood = (childId: string | null) => {
      if (!childId || !layout.kin.has(childId)) return false
      const link = family?.children.find((child) => child.person_id === childId)
      if (!family || !link || !partners.length) return true
      return layout.birthParentsOf(family, link).some((id) => layout.kin.has(id))
    }
    const connector: FamilyConnector = {
      familyId: draw.familyId,
      join: null,
      stem: null,
      bar: null,
      drops: [],
      links: [],
    }
    let stemX: number
    let stemTop: number
    if (parents.length === 2) {
      const [l, r] = parents as [PlacedNode, PlacedNode]
      const y = top + o.nodeH / 2
      connector.join = { x1: l.x + l.w, y1: y, x2: r.x, y2: y, dashed: !!family?.ended }
      if (family && marriedLine(family)) connector.join.double = true
      if (partners.length && !partners.some((id) => layout.kin.has(id))) connector.join.quiet = true
      stemX = (l.x + l.w + r.x) / 2
      stemTop = y
      const text = family ? marriageText(family) : ''
      if (text)
        labels.push({
          familyId: draw.familyId,
          x: stemX,
          y: top + o.nodeH + (o.gapY < 50 ? 3 : 4),
          above: false,
          text,
          ended: !!family?.ended,
        })
    } else {
      const p = parents[0]!
      stemX = p.x + p.w / 2
      stemTop = p.w === 0 ? top + o.nodeH : top + (p.kind === 'pill' ? o.pillH : o.nodeH)
    }
    const children = draw.children
      .map((key) => byKey.get(key))
      .filter((n): n is PlacedNode => !!n && n.row === row + 1)
    const dashed = draw.dashed
      .map((id) => personNode.get(id))
      .filter((n): n is PlacedNode => !!n && n.row === row + 1)
    const linked = draw.linked
      .map((id) => personNode.get(id))
      .filter((n): n is PlacedNode => !!n && n.row === row + 1)
    // An adopted child's line is a family line when a partner who adopted them is the focus's
    // blood relative. Fostering makes no one a descendant (as for the family sides), so a
    // foster child's double line stays quiet. A "+N" pill hangs from its owner.
    const linkOf = (node: PlacedNode) =>
      node.kind === 'pill'
        ? undefined
        : family?.children.find((child) => child.person_id === node.personId)
    const adopted = (node: PlacedNode) => {
      const link = linkOf(node)
      return !!family && !!link && childLine(family, link) === 'adopted'
    }
    const lineOf = (node: PlacedNode) => {
      if (node.kind === 'pill') return layout.kin.has(node.personId ?? '')
      const link = linkOf(node)
      if (!family || !link || !adopted(node)) return blood(node.personId)
      return (
        [
          [family.partner1_id, link.relation1],
          [family.partner2_id, link.relation2],
        ] as const
      ).some(([id, relation]) => !!id && relation === 'adopted' && layout.kin.has(id))
    }
    const anyBlood = [...children, ...dashed, ...linked].some(lineOf)
    if (!children.length && !dashed.length && !linked.length) {
      if (connector.join) connectors.push(connector)
      continue
    }
    if (children.length) {
      const xs = [stemX, ...children.map((c) => c.x + c.w / 2)]
      pending.push({
        connector,
        x1: Math.min(...xs),
        x2: Math.max(...xs),
        row,
        kind: 'bar',
        quiet: !children.some(lineOf),
        stemX,
      })
      for (const child of children) {
        const segment: Segment = {
          x1: child.x + child.w / 2,
          y1: 0,
          x2: child.x + child.w / 2,
          y2: child.y,
        }
        if (!lineOf(child)) segment.quiet = true
        if (adopted(child)) segment.double = true
        connector.drops.push({ key: child.key, segment })
      }
    }
    for (const [list, isDashed] of [
      [dashed, true],
      [linked, false],
    ] as const) {
      for (const child of list) {
        const toward = stemX < child.x + child.w / 2 ? -1 : 1
        const childX = child.x + child.w / 2 + toward * Math.min(14, child.w / 4)
        pending.push({
          connector,
          x1: Math.min(stemX, childX),
          x2: Math.max(stemX, childX),
          row,
          kind: 'link',
          dashed: isDashed,
          quiet: !lineOf(child),
          double: adopted(child),
          key: child.key,
          childX,
          childTop: child.y,
          stemX,
        })
      }
    }
    // The stem is solid when a line leaves it for a child drawn here or beside a partner.
    connector.stem = {
      x1: stemX,
      y1: stemTop,
      x2: stemX,
      y2: stemTop,
      dashed: !children.length && !linked.length,
    }
    if (!anyBlood) connector.stem.quiet = true
    connectors.push(connector)
  }

  placeLanes(pending, nodes, connectors, labels, o)

  let minX = Number.POSITIVE_INFINITY
  let minY = Number.POSITIVE_INFINITY
  let maxX = Number.NEGATIVE_INFINITY
  let maxY = Number.NEGATIVE_INFINITY
  for (const node of nodes) {
    minX = Math.min(minX, node.x)
    minY = Math.min(minY, node.y)
    maxX = Math.max(maxX, node.x + node.w)
    maxY = Math.max(maxY, node.y + node.h)
  }
  for (const label of labels) {
    const half = label.text.length * 3.4 + 8
    minX = Math.min(minX, label.x - half)
    maxX = Math.max(maxX, label.x + half)
  }
  const downMarked = new Set(
    tree.more_down
      .map((entry) => entry.person_id)
      .filter((id) => personNode.has(id) && !layout.pilled.has(id)),
  )
  return {
    nodes,
    connectors,
    labels,
    bounds: { minX, minY, maxX, maxY },
    personNode,
    downMarked,
    ghostless: layout.ghostless,
    newerOnTop: false,
    options: o,
  }
}
