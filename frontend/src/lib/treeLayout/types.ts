/** What the layout reads (a `/api/tree` window) and what it gives (nodes, connectors,
 * labels, bounds). */

import { type TreeLayoutOptions } from './options'

type Relation = 'birth' | 'adopted' | 'foster' | 'unknown'

export interface TreeInputPerson {
  id: string
  generation: number
  sex?: string
  /** Brothers and sisters stand in birth order (`sort_key`); undated ones where the family lists them. */
  birth?: { date: { sort_key: number | null } | null } | null
}

export interface TreeInputFamily {
  id: string
  partner1_id: string | null
  partner2_id: string | null
  children: { person_id: string; position: number; relation1: Relation; relation2: Relation }[]
  /** A married couple's line is double (koseki style); partners' and unknown ones single. */
  kind?: 'married' | 'partners' | 'unknown'
  marriage: string | null
  divorce: string | null
  ended: boolean
}

export interface TreeInput {
  focus_id: string | null
  people: TreeInputPerson[]
  families: TreeInputFamily[]
  missing_parents: {
    person_id: string
    family_id: string | null
    missing: number
    direct: boolean
  }[]
  more_up: { person_id: string; hidden: number }[]
  more_down: { person_id: string; hidden: number }[]
}

export type NodeKind = 'person' | 'ref' | 'ghost' | 'pill'

export interface PlacedNode {
  key: string
  kind: NodeKind
  /** person / ref: who; ghost: the child whose parents are missing; pill: whose relatives are hidden. */
  personId: string | null
  row: number
  x: number
  y: number
  w: number
  h: number
  /** ghost: the family to complete, if it exists, and how many parents are missing. */
  familyId?: string | null
  missing?: number
  /** ghost of one parent: the slot it stands for. */
  slot?: 'father' | 'mother' | 'parent'
  /** pill: how many relatives are hidden. */
  hidden?: number
  /** person: on the focus's ancestor line (extending `up` reveals more) or descendant line. */
  line?: 'up' | 'down' | 'side'
}

export interface Segment {
  x1: number
  y1: number
  x2: number
  y2: number
  dashed?: boolean
  /** Not a blood line of the focus: a line to someone who is not a blood relative's child by
   * birth (an in-law's parents to the in-law and their brothers and sisters; a link
   * of unknown relation counts as birth; an adopted child's line is a family line when a
   * partner who adopted them is a blood relative, a foster child's stays quiet), or a couple line between two people neither
   * of whom is the focus's blood relative. */
  quiet?: boolean
  /** Koseki style: a married couple's line (not ended), and the drop to an adopted or foster
   * child (no parent there by birth), are drawn as two parallel lines. The segment is their
   * centre line. */
  double?: boolean
}

export interface FamilyConnector {
  familyId: string
  /** The couple line between the partners. */
  join: Segment | null
  stem: Segment | null
  bar: Segment | null
  drops: { key: string; segment: Segment }[]
  /** A child drawn elsewhere: a dashed path to a child drawn under another family (adoptive,
   * foster), a plain one to someone drawn beside their partner (an in-law whose parents stand
   * apart). */
  links: { key: string; segments: Segment[] }[]
}

export interface MarriageLabel {
  familyId: string
  x: number
  /** The label's top edge, or its bottom edge when `above` (newer generations on top: the
   * stem leaves the couple upwards). */
  y: number
  above: boolean
  text: string
  ended: boolean
}

export interface TreeLayout {
  nodes: PlacedNode[]
  connectors: FamilyConnector[]
  labels: MarriageLabel[]
  bounds: { minX: number; minY: number; maxX: number; maxY: number }
  /** The drawn node of each person. */
  personNode: Map<string, PlacedNode>
  /** People with hidden descendants and no "+N" pill: their node carries a badge. */
  downMarked: Set<string>
  /** People with missing parents whose ghost slot is left out because its line would cross
   * another family's children bar (a sibling bar passing over them). */
  ghostless: Set<string>
  /** Descendants above, ancestors below: the classic layout with its rows mirrored. */
  newerOnTop: boolean
  options: TreeLayoutOptions
}
