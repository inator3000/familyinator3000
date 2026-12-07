/**
 * The tree page's cards: which lines they show, the photo size and the style (photo left or
 * on top), all from the member's tree settings. Every card of a tree has the same size, so
 * the layout's node width and height come from here; a line switched on is room on every
 * card, even for a person who lacks that field. The mini diagram keeps its own fixed card.
 */
import type { TreeSettings } from '../api/contracts'
import type { TreeLayoutOptions } from './treeLayout'

export type CardField = TreeSettings['card_fields'][number]
export type AvatarSize = TreeSettings['avatar_size']
export type CardStyle = TreeSettings['card_style']

export interface CardLook {
  fields: readonly CardField[]
  avatar: AvatarSize
  style: CardStyle
}

/** Photo sizes in px, desktop and phone. Small is the card's portrait before the setting. */
const AVATAR_PX: Record<AvatarSize, { desktop: number; compact: number }> = {
  small: { desktop: 28, compact: 24 },
  medium: { desktop: 40, compact: 32 },
  large: { desktop: 56, compact: 44 },
}

/** Each text line's height in px (CSS sets the same `line-height`s), desktop and phone. */
const LINE = {
  desktop: { given: 15, patronymic: 14, surname: 14, years: 13, city: 13, kin: 13 },
  compact: { given: 14, patronymic: 13, surname: 13, years: 13, city: 12, kin: 12 },
} as const

/** The years' second row (CSS: the canvas years' 12 px `line-height`), when a lifespan does
 * not fit on one: every card of the tree gets it, so they keep one size. */
export const YEARS_WRAP = 12

/** The space between the name (given, patronymic, surname) and the facts below it (relation,
 * years, city), so that the two read as two blocks; the card grows by it. */
const NAME_GAP = { desktop: 4, compact: 3 } as const

/** The side card's size before the setting: 140 × 60 (116 × 52 on the phone). The extra width
 * for a patronymic is measured in ui-kit's Inter (Cyrillic since 1.8.0) at 11.5 px / 500: the
 * longest common ones, «Олександрович» 90.2 px and «Володимирівна» 88.2 px, fit the desktop's
 * 97 px column, and «Олександрович» 82.4 px the phone's 83 px. */
const SIDE = {
  desktop: { w: 140, h: 60, minPad: 8, patronymic: 12, age: 18, relation: 24 },
  compact: { w: 116, h: 52, minPad: 7, patronymic: 12, age: 20, relation: 20 },
} as const

/** The photo-on-top card: its width, the padding above and below, the photo's gap, and the
 * least width of a card its photo widens (`wide`). On the desktop that is the large photo's
 * card, 144 px for the marks; 146 keeps its 128 px text column wide enough for the surname at
 * 11.5 px / 500 in ui-kit's Inter: «Кравченко-Заболотна» is 127.3 px (125.6 px at 400, whole
 * in the 126 px column before). On the phone it is cut at either weight, so it stays. */
const TOP = {
  desktop: { w: 128, pad: 9, gap: 5, wide: 146 },
  compact: { w: 108, pad: 7, gap: 4, wide: 0 },
} as const

/** The marks' row (no source, conflict, living): in the bottom right corner with the photo left
 * (its distance from the bottom and its height), in the top right one with the photo on top.
 * `w` is all three marks with their gaps (11 + 3 + 12 + 3 + 7 px; 11 + 3 + 11 + 3 + 7 on a
 * phone), `right` its distance from the edge. */
const MARKS = {
  desktop: { bottom: 6, h: 12, w: 36, right: 6 },
  compact: { bottom: 5, h: 11, w: 35, right: 5 },
} as const
/** The card's 1 px border (`right` is measured inside it) and 1 px between the marks and a
 * photo on top. */
const MARKS_CLEAR = 2

export type CardLine = keyof typeof LINE.desktop

export interface CardMetrics {
  nodeW: number
  nodeH: number
  portrait: number
  /** The text block's height: every line switched on, so a missing field leaves its row empty;
   * the gap after the name included. */
  text: number
  /** The space after the surname, before the first fact line. */
  nameGap: number
  /** The lines that share a row with the marks and end short of them. */
  besideMarks: CardLine[]
}

/** The lines a member chose that the archive lets cards show: Settings → Names' «Patronymics»
 *  off takes the patronymic line away and leaves the choice as it is for when it is back on. */
export function shownCardFields(
  fields: readonly CardField[],
  patronymics: boolean,
): readonly CardField[] {
  return patronymics ? fields : fields.filter((field) => field !== 'patronymic')
}

/** Relation and distance share one line, "great-uncle · 1/8". */
const showsKin = (look: CardLook) =>
  look.fields.includes('relation') || look.fields.includes('distance')

/** The lines a card shows, top to bottom; age shares the years line, and the relation line
 * follows the name, clear of the marks' row at the bottom. */
function cardLines(look: CardLook): CardLine[] {
  return [
    'given',
    ...(look.fields.includes('patronymic') ? (['patronymic'] as const) : []),
    'surname',
    ...(showsKin(look) ? (['kin'] as const) : []),
    'years',
    ...(look.fields.includes('city') ? (['city'] as const) : []),
  ]
}

interface Related {
  kinship: { name: string; coefficient: string | null } | null
}

/** The relation line of a card: the relation to the person the tree counts from (its centre)
 * and the coefficient of relationship, each when its field is on: "great-uncle · 1/8",
 * "great-uncle", "1/8". Empty for that person and for someone not connected to them; an
 * in-law's distance is 0 and shows no number. */
export function cardKin(person: Related, fields: readonly CardField[]): string {
  const kin = person.kinship
  if (!kin) return ''
  const parts = [
    fields.includes('relation') ? kin.name : '',
    fields.includes('distance') ? (kin.coefficient ?? '') : '',
  ]
  return parts.filter(Boolean).join(' · ')
}

/** `yearsLines`: 2 when some card's lifespan does not fit on one row, broken after its dash. */
export function cardMetrics(look: CardLook, compact: boolean, yearsLines: 1 | 2 = 1): CardMetrics {
  const device = compact ? 'compact' : 'desktop'
  const portrait = AVATAR_PX[look.avatar][device]
  const nameGap: number = NAME_GAP[device]
  const height = (line: CardLine) =>
    LINE[device][line] + (line === 'years' && yearsLines === 2 ? YEARS_WRAP : 0)
  const lines = cardLines(look).reduce((sum, line) => sum + height(line), nameGap)
  if (look.style === 'top') {
    // The marks sit in the top corner, by the photo: a big photo widens the card so that all
    // three stay clear of it.
    const top = TOP[device]
    const marks = MARKS[device]
    const byMarks = portrait + 2 * (marks.right + marks.w + MARKS_CLEAR)
    const nodeW = byMarks > top.w ? Math.max(byMarks, top.wide) : top.w
    const nodeH = top.pad * 2 + portrait + top.gap + lines
    return { nodeW, nodeH, portrait, text: lines, nameGap, besideMarks: [] }
  }
  const side = SIDE[device]
  const base = cardLines({ ...look, fields: [] }).reduce((s, line) => s + LINE[device][line], 0)
  // The padding the card had around its three lines before the setting (and before the name's
  // gap, which the card adds to its height), at least `minPad` around the photo.
  const pad = side.h - base
  const nodeH = Math.max(lines + pad, portrait + side.minPad * 2)
  // The text block is centred; the marks' row is at the bottom.
  const marks = MARKS[device]
  const row = [nodeH - marks.bottom - marks.h, nodeH - marks.bottom]
  let y = (nodeH - lines) / 2
  const besideMarks: CardLine[] = []
  for (const line of cardLines(look)) {
    const end = y + height(line)
    if (end > row[0]! && y < row[1]!) besideMarks.push(line)
    y = line === 'surname' ? end + nameGap : end
  }
  return {
    // The text column keeps its width, a little wider for the patronymic ("Костянтинович"
    // whole), more for the age ("1911–1985 (74)" before the marks) and the relation
    // ("second cousin · 1/32"); a bigger photo widens the card.
    nodeW:
      side.w +
      portrait -
      AVATAR_PX.small[device] +
      Math.max(
        look.fields.includes('patronymic') ? side.patronymic : 0,
        look.fields.includes('age') ? side.age : 0,
        look.fields.includes('relation') ? side.relation : 0,
      ),
    nodeH,
    portrait,
    text: lines,
    nameGap,
    besideMarks,
  }
}

/** The layout's options with the card size of this look. */
export function cardLayoutOptions(
  base: TreeLayoutOptions,
  look: CardLook,
  compact: boolean,
  yearsLines: 1 | 2 = 1,
): TreeLayoutOptions {
  const { nodeW, nodeH } = cardMetrics(look, compact, yearsLines)
  return { ...base, nodeW, nodeH }
}

interface DateBounds {
  earliest: string | null
  latest: string | null
}
interface AgedPerson {
  living: boolean
  approx: boolean
  age: number | null
  age_at_death: number | null
  birth: { date: DateBounds | null } | null
  death: { date: DateBounds | null } | null
}

/** A date's first and last day may be this far apart (in years) and still give an age. */
const WIDEST = 12

const day = (iso: string) => Date.parse(`${iso}T00:00:00Z`)
const middle = (bounds: DateBounds): number | null =>
  bounds.earliest && bounds.latest ? (day(bounds.earliest) + day(bounds.latest)) / 2 : null
const spanYears = (bounds: DateBounds): number =>
  (day(bounds.latest!) - day(bounds.earliest!)) / (365.2425 * 864e5)

function wholeYears(from: number, to: number): number {
  const a = new Date(from)
  const b = new Date(to)
  let years = b.getUTCFullYear() - a.getUTCFullYear()
  if (
    b.getUTCMonth() < a.getUTCMonth() ||
    (b.getUTCMonth() === a.getUTCMonth() && b.getUTCDate() < a.getUTCDate())
  )
    years -= 1
  return years
}

/**
 * The age a card shows after the years: "74", "~52", or '' when it is unknown.
 *
 * The summary's `age` (living) and `age_at_death` are only set when every day the dates can
 * mean gives the same number, so a birth recorded as a bare year ("1972") has none. Then the
 * age is reckoned from the middle of each date's range, as "1911–1985" reads: 74. It gets a
 * "~" when a date is approximate (abt., est., cal., bet.). An open date ("bef. 1900"), a
 * dead person without a death date and a date wider than twelve years give nothing.
 */
export function cardAge(person: AgedPerson, today: string): string {
  const known = person.living ? person.age : person.age_at_death
  if (known !== null && known !== undefined) return String(known)
  const birth = person.birth?.date
  const end = person.living ? { earliest: today, latest: today } : person.death?.date
  if (!birth || !end) return ''
  const from = middle(birth)
  const to = middle(end)
  if (from === null || to === null) return ''
  if (spanYears(birth) > WIDEST || spanYears(end) > WIDEST) return ''
  const years = wholeYears(from, to)
  if (years < 0) return ''
  return person.approx ? `~${years}` : String(years)
}
