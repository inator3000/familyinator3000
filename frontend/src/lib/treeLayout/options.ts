/** The layout's sizes: the desktop, phone and family-card options. */

export interface TreeLayoutOptions {
  nodeW: number
  nodeH: number
  /** Between two partners joined by a couple line. */
  gapX: number
  /** Between separate units in one row. */
  unitGap: number
  /** Between rows; marriage labels and children bars live here. */
  gapY: number
  refW: number
  pillW: number
  pillH: number
  /** The height of the hop (bridge) a line makes over another it crosses, and the base of a
   * double line's strand spacing (`doubleOffset` in treeLines). */
  jump: number
  /** How far a bridge reaches either side of the line it jumps: wide enough that a clear gap
   * shows between the arc and that line. */
  bridge: number
}

export const DESKTOP_LAYOUT: TreeLayoutOptions = {
  nodeW: 140,
  nodeH: 60,
  gapX: 20,
  unitGap: 28,
  gapY: 56,
  refW: 104,
  pillW: 46,
  pillH: 22,
  jump: 5,
  bridge: 8,
}

export const COMPACT_LAYOUT: TreeLayoutOptions = {
  nodeW: 116,
  nodeH: 52,
  gapX: 18,
  unitGap: 22,
  gapY: 44,
  refW: 92,
  pillW: 40,
  pillH: 20,
  jump: 4,
  bridge: 6.5,
}

/** The family card's diagram on a desktop (the person page, the dashboard): the tree's card,
 * 2 px wider so that a 13-letter surname reads whole in ui-kit's Inter next to the photo
 * («Гайворонський» 86.8 px at 11.5 px; the column is 87 px). */
export const MINI_DESKTOP_LAYOUT: TreeLayoutOptions = { ...DESKTOP_LAYOUT, nodeW: 142 }

/** The family card's diagram on a phone: small enough that three generations fit 390 px. */
export const MINI_LAYOUT: TreeLayoutOptions = {
  nodeW: 94,
  nodeH: 46,
  gapX: 8,
  unitGap: 10,
  gapY: 34,
  refW: 76,
  pillW: 34,
  pillH: 18,
  jump: 3,
  bridge: 5,
}
