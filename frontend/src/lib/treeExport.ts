/**
 * The tree as a picture (#44): the whole drawn window as one SVG, with the cards, family-side
 * stripes, reference cards, wires and marriage labels of the tree page, and a title. The PNG
 * is the same SVG rasterised (`pngScale` caps its size).
 *
 * Pure: the layout, the tree, the member's card settings, a palette, the portraits as data
 * URIs and a text measure in, an SVG string out. The page's controls stay out of the picture:
 * the "Add parents" slots, the "+N" pills and hidden-relative badges, the selection and focus
 * rings, the "You" chip and the corner marks (no source, conflict, living), which the legend
 * explains on screen only.
 */
import type { Tree, TreePerson } from '../api/contracts'
import { givenName, nodeSurname, nodeYears, surnameUnknown } from './people'
import {
  type CardLook,
  type CardMetrics,
  cardAge,
  cardKin,
  cardLayoutOptions,
  cardMetrics,
  YEARS_WRAP,
} from './treeCards'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  type PlacedNode,
  type TreeLayout,
} from './treeLayout'
import { wirePaths } from './treeLines'
import { type FamilySide, familySides } from './treeSides'

export interface ExportPalette {
  background: string
  card: string
  border: string
  text: string
  muted: string
  dim: string
  wire: string
  /** The marriage labels' fill. */
  label: string
  /** The reference card's arrow. */
  accent: string
  sides: Record<FamilySide, string>
}

/** For printing: white paper, dark text, grey wires; the family sides keep their hues. */
export const LIGHT_PALETTE: ExportPalette = {
  background: '#ffffff',
  card: '#ffffff',
  border: '#b9bcc6',
  text: '#16171d',
  muted: '#4a4d57',
  dim: '#6b6e78',
  wire: '#8c8f99',
  label: '#ffffff',
  accent: '#4255c9',
  // The page's hues (sky, rose, purple, yellow) are tuned for the dark card and fade on paper
  // (sky 1.8:1, yellow 1.3:1 on white). The same four families, darker: each 3.2:1 or more on
  // white, and any two apart by a CIEDE2000 of 22 or more in normal, protan, deutan and tritan
  // vision (Machado 2009, as tailwind.css measures the page's): sky / purple under deutan 22.5,
  // the rest 24 or more (wine / ochre under tritan 24.4).
  sides: {
    paternal: '#4497d2',
    maternal: '#8b333e',
    'partner-paternal': '#6228bb',
    'partner-maternal': '#b7852a',
  },
}

/** The app's font stack (the kit's body font). */
export const EXPORT_FONT = "Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"

/** The width of `text` set in a canvas `font` ("600 12.5px Inter, …"). */
export type Measure = (text: string, font: string) => number

export interface TreeExportInput {
  tree: Tree
  /** From `exportLayout`. */
  layout: TreeLayout
  look: CardLook
  /** The phone's card sizes, as the page draws them there. */
  compact: boolean
  /** Family-side stripes (the member's tree setting). */
  sides: boolean
  palette: ExportPalette
  /** Portraits as data URIs by person id; null draws every portrait as the placeholder. */
  photos: ReadonlyMap<string, string> | null
  measure: Measure
  /** The browser's calendar day, "2026-10-21": the title's date and the cards' ages. */
  today: string
  fontFamily?: string
  /** 2 when a lifespan needs the years' second row (`exportYearsLines`); the layout too. */
  yearsLines?: 1 | 2
}

export interface TreeExport {
  svg: string
  width: number
  height: number
}

/**
 * The page's layout for the same window and cards, without the "Add parents" slots and the
 * "+N" pills: laid out again without them, so that no wire leads to an empty slot.
 */
export function exportLayout(
  tree: Tree,
  look: CardLook,
  {
    compact,
    newerOnTop,
    yearsLines = 1,
  }: { compact: boolean; newerOnTop: boolean; yearsLines?: 1 | 2 },
): TreeLayout {
  const options = cardLayoutOptions(
    compact ? COMPACT_LAYOUT : DESKTOP_LAYOUT,
    look,
    compact,
    yearsLines,
  )
  return layoutTree({ ...tree, missing_parents: [], more_up: [], more_down: [] }, options, {
    newerOnTop,
  })
}

// -- typography: the tree page's CSS (TreeDrawing.vue), desktop and phone -----------------

type Line = 'given' | 'patronymic' | 'surname' | 'kin' | 'years' | 'city'
type Tone = 'text' | 'muted' | 'dim'
interface LineType {
  size: number
  weight: number
  /** The line box's height, its top margin included. */
  height: number
  top: number
  tone: Tone
}
const TYPE: Record<'desktop' | 'compact', Record<Line, LineType>> = {
  desktop: {
    given: { size: 12.5, weight: 600, height: 15, top: 0, tone: 'text' },
    patronymic: { size: 11.5, weight: 500, height: 14, top: 0, tone: 'text' },
    surname: { size: 11.5, weight: 500, height: 14, top: 0, tone: 'text' },
    kin: { size: 10, weight: 400, height: 13, top: 0, tone: 'muted' },
    years: { size: 10, weight: 400, height: 13, top: 1, tone: 'dim' },
    city: { size: 10, weight: 400, height: 13, top: 0, tone: 'muted' },
  },
  compact: {
    given: { size: 11.5, weight: 600, height: 14, top: 0, tone: 'text' },
    patronymic: { size: 10.5, weight: 500, height: 13, top: 0, tone: 'text' },
    surname: { size: 10.5, weight: 500, height: 13, top: 0, tone: 'text' },
    kin: { size: 9.5, weight: 400, height: 12, top: 0, tone: 'muted' },
    years: { size: 9.5, weight: 400, height: 13, top: 1, tone: 'dim' },
    city: { size: 9.5, weight: 400, height: 12, top: 0, tone: 'muted' },
  },
}
/** The "unknown" surname placeholder: muted and regular, so it does not read as a surname. */
const PLACEHOLDER: Partial<LineType> = { weight: 400, tone: 'muted' }
/** The card's padding (left, right; top on a photo-on-top card), the photo's gap, the corner. */
const BOX = {
  desktop: { left: 9, right: 8, topPad: 9, topSide: 8, gap: 8, topGap: 5, radius: 9, stripe: 4 },
  compact: { left: 7, right: 6, topPad: 7, topSide: 6, gap: 6, topGap: 4, radius: 8, stripe: 3 },
} as const
const LABEL = {
  desktop: { size: 10.5, height: 14, padX: 7, padY: 1 },
  compact: { size: 9.5, height: 13, padX: 6, padY: 0 },
} as const
/** Inter's ascender and descender (em): CSS centres them in the line box. */
const ASCENT = 0.96875
const DESCENT = 0.2421875
const MARGIN = 32
const TITLE = { size: 15, weight: 600, height: 20, gap: 20 }

const MONTHS = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
]
/** "2026-10-21" → "21 October 2026". */
function longDate(day: string): string {
  const [year, month, date] = day.split('-').map(Number)
  return `${date} ${MONTHS[month! - 1]} ${year}`
}

/** Characters XML 1.0 cannot hold at all (C0 controls but tab and line breaks,
 * lone surrogates, U+FFFE/FFFF): left out, so a value stored before the API
 * refused them cannot break the file. */
const XML_FORBIDDEN = /[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu
const escape = (text: string) =>
  text
    .replace(XML_FORBIDDEN, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
/** Coordinates to two decimals, without trailing zeros. */
const n = (value: number) => String(Math.round(value * 100) / 100)

/** The placeholder's warm tones: the same per person as `Portrait.vue`. */
const TONES = [
  ['#6b5238', '#3b2c1e'],
  ['#7a5a3c', '#45321f'],
  ['#5c4a3a', '#2f261c'],
  ['#846244', '#4a3521'],
  ['#6f5a46', '#3a2e22'],
  ['#8a6a4a', '#4e3a26'],
  ['#5a4634', '#30261b'],
  ['#75593b', '#3d2d1c'],
] as const
function toneOf(id: string): number {
  let hash = 0
  for (const char of id) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return hash % TONES.length
}

/** The card's text column: right of the photo, or under it on a photo-on-top card. */
function textWidth(look: CardLook, compact: boolean): number {
  const box = BOX[compact ? 'compact' : 'desktop']
  const m = cardMetrics(look, compact)
  return look.style === 'top'
    ? m.nodeW - 2 - box.topSide * 2
    : m.nodeW - 2 - box.left - box.right - m.portrait - box.gap
}

/** "c.1890–<1933 (~43)": a card's years, with the age when it is on and known. */
function cardYears(person: TreePerson, look: CardLook, today: string): string {
  const age = look.fields.includes('age') ? cardAge(person, today) : ''
  const years = nodeYears(person.lifespan)
  return age ? `${years} (${age})` : years
}

/**
 * Whether the export's cards need the years' second row, as the page decides it: 2 when any
 * drawn person's years are wider than the card's text column.
 */
export function exportYearsLines(
  tree: Tree,
  look: CardLook,
  { compact, measure, today }: { compact: boolean; measure: Measure; today: string },
  fontFamily = EXPORT_FONT,
): 1 | 2 {
  const line = TYPE[compact ? 'compact' : 'desktop'].years
  const font = `${line.weight} ${line.size}px ${fontFamily}`
  const width = textWidth(look, compact)
  return tree.people.some((person) => measure(cardYears(person, look, today), font) > width) ? 2 : 1
}

/** The years on one row, or on two broken where the page breaks them (as late as fits: before
 * the age, else after the dash); the second row is cut with an ellipsis only when even two do
 * not hold them. */
function yearsRows(text: string, font: string, width: number, measure: Measure): string[] {
  if (measure(text, font) <= width) return [text]
  const breaks = [text.indexOf(' ('), text.indexOf('–') + 1].filter((at) => at > 0)
  for (const at of breaks) {
    const first = text.slice(0, at).trimEnd()
    if (measure(first, font) <= width) return [first, text.slice(at).trimStart()]
  }
  return [text]
}

/** The longest start of `text` that fits `width`, with an ellipsis when it was cut. */
function fitText(text: string, font: string, width: number, measure: Measure): string {
  if (!text || measure(text, font) <= width) return text
  const chars = Array.from(text)
  let low = 0
  let high = chars.length - 1
  while (low < high) {
    const mid = Math.ceil((low + high) / 2)
    if (measure(`${chars.slice(0, mid).join('').trimEnd()}…`, font) <= width) low = mid
    else high = mid - 1
  }
  return low ? `${chars.slice(0, low).join('').trimEnd()}…` : ''
}

/** Ukrainian (and Russian) letters in Latin, by the national transliteration (2010), as the
 * archive's search key spells them (backend `app/domain/names.py`): the second form of є, ї, й,
 * ю, я starts a word, "зг" is "zgh", apostrophes are dropped. */
const LATIN: Record<string, string | [string, string]> = {
  а: 'a',
  б: 'b',
  в: 'v',
  г: 'h',
  ґ: 'g',
  д: 'd',
  е: 'e',
  є: ['ie', 'ye'],
  ж: 'zh',
  з: 'z',
  и: 'y',
  і: 'i',
  ї: ['i', 'yi'],
  й: ['i', 'y'],
  к: 'k',
  л: 'l',
  м: 'm',
  н: 'n',
  о: 'o',
  п: 'p',
  р: 'r',
  с: 's',
  т: 't',
  у: 'u',
  ф: 'f',
  х: 'kh',
  ц: 'ts',
  ч: 'ch',
  ш: 'sh',
  щ: 'shch',
  ь: '',
  ю: ['iu', 'yu'],
  я: ['ia', 'ya'],
  ы: 'y',
  э: 'e',
  ё: 'io',
  ѣ: 'e',
  ъ: '',
}
const APOSTROPHES = "'’ʼ`"
function latin(text: string): string {
  let out = ''
  let start = true
  let previous = ''
  for (const char of text) {
    // An apostrophe is no word break: "Мар'яна" is "Mariana".
    if (APOSTROPHES.includes(char)) continue
    const latin = LATIN[char]
    if (char === 'г' && previous === 'з') out += 'gh'
    else
      out += latin === undefined ? char : typeof latin === 'string' ? latin : latin[start ? 1 : 0]
    start = !/\p{L}/u.test(char)
    previous = char
  }
  // Other accented letters lose their marks ("Nováková" → "novakova").
  return out.normalize('NFKD').replace(/\p{M}/gu, '')
}

/** "family-tree-oksana-kovalenko-2026-10-21.svg": the focus's name in Latin letters, since
 * browsers and messengers do not all keep other scripts in a file name. */
export function exportFileName(focusName: string, today: string, ext: 'svg' | 'png'): string {
  const slug = latin(focusName.toLowerCase())
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
    .replace(/-+$/, '')
  return `family-tree-${slug ? `${slug}-` : ''}${today}.${ext}`
}

/** The PNG's pixels per SVG unit: 2× when that stays within ~16 MP and 16384 px a side (phone
 * browsers refuse bigger canvases), else as much as fits. */
export const PNG_MAX_PIXELS = 16_000_000
export const PNG_MAX_SIDE = 16_384
export function pngScale(width: number, height: number): number {
  const byArea = Math.sqrt(PNG_MAX_PIXELS / (width * height))
  const bySide = PNG_MAX_SIDE / Math.max(width, height)
  return Math.min(2, byArea, bySide)
}

/** The sheet's size without the title: what the PNG's scale is reckoned from before the
 * export (a title wider than the tree only widens it). */
export function sheetSize(layout: TreeLayout): { width: number; height: number } {
  const b = layout.bounds
  return {
    width: Math.ceil(b.maxX - b.minX + MARGIN * 2),
    height: Math.ceil(b.maxY - b.minY + TITLE.height + TITLE.gap + MARGIN * 2),
  }
}

export function buildTreeSvg(input: TreeExportInput): TreeExport {
  const { tree, layout, look, compact, palette, measure, today } = input
  const family = input.fontFamily ?? EXPORT_FONT
  const device = compact ? 'compact' : 'desktop'
  const type = TYPE[device]
  const box = BOX[device]
  const yearsLines = input.yearsLines ?? 1
  const metrics = cardMetrics(look, compact, yearsLines)
  const people = new Map(tree.people.map((person) => [person.id, person]))
  const sideMap = input.sides ? familySides(tree).sides : null
  const fontOf = (size: number, weight: number) => `${weight} ${size}px ${family}`
  const colour = (tone: Tone) => palette[tone]
  const defs: string[] = []
  const body: string[] = []
  let clips = 0

  // Text whose top edge (of its line box) is at `top`.
  function text(
    content: string,
    x: number,
    top: number,
    line: LineType,
    width: number,
    anchor: 'start' | 'middle' = 'start',
    fill = colour(line.tone),
  ): string {
    const fitted = fitText(content, fontOf(line.size, line.weight), width, measure)
    if (!fitted) return ''
    const lineTop = top + line.top
    const room = line.height - line.top
    const baseline = lineTop + (room - (ASCENT + DESCENT) * line.size) / 2 + ASCENT * line.size
    return (
      `<text x="${n(x)}" y="${n(baseline)}" font-size="${line.size}"` +
      (line.weight !== 400 ? ` font-weight="${line.weight}"` : '') +
      (anchor === 'middle' ? ' text-anchor="middle"' : '') +
      ` fill="${fill}">${escape(fitted)}</text>`
    )
  }

  // -- wires ----------------------------------------------------------------------------
  const wires = wirePaths(layout, layout.options.jump, layout.options.bridge)
  const wire = (d: string, extra: string) =>
    d ? `<path d="${d}" fill="none" stroke="${palette.wire}"${extra}/>` : ''
  body.push(
    '<g class="wires">',
    wire(wires.solid, ' stroke-width="1.5"'),
    wire(wires.dashed, ' stroke-width="1.5" stroke-dasharray="4 3"'),
    wire(wires.quiet, ' stroke-width="2" stroke-dasharray="0 4" stroke-linecap="round"'),
    wire(wires.quietDashed, ' stroke-width="2" stroke-dasharray="2 4 0 4" stroke-linecap="round"'),
    '</g>',
  )

  // -- marriage labels --------------------------------------------------------------------
  const label = LABEL[device]
  for (const mark of layout.labels) {
    const font = fontOf(label.size, 400)
    const w = measure(mark.text, font) + label.padX * 2 + 2
    const h = label.height + label.padY * 2 + 2
    const top = mark.above ? mark.y - h : mark.y
    const tone = mark.ended ? palette.dim : palette.muted
    body.push(
      `<g class="marriage"><rect x="${n(mark.x - w / 2 + 0.5)}" y="${n(top + 0.5)}" width="${n(w - 1)}" height="${n(h - 1)}" rx="${n((h - 1) / 2)}" fill="${palette.label}" stroke="${palette.border}"${mark.ended ? ' stroke-dasharray="3 2"' : ''}/>`,
      `${text(mark.text, mark.x, top + 1 + label.padY, { size: label.size, weight: 400, height: label.height, top: 0, tone: 'muted' }, Number.POSITIVE_INFINITY, 'middle', tone)}</g>`,
    )
  }

  // -- cards ------------------------------------------------------------------------------
  const usedTones = new Set<number>()
  function portrait(person: TreePerson, x: number, y: number, size: number): string {
    const r = size / 2
    const cx = x + r
    const cy = y + r
    const ring = `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r - 0.5)}" fill="none" stroke="rgba(0,0,0,0.25)"/>`
    const id = `p${clips++}`
    defs.push(`<clipPath id="${id}"><circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r)}"/></clipPath>`)
    const photo = input.photos?.get(person.id)
    if (photo)
      return `<image href="${photo}" x="${n(x)}" y="${n(y)}" width="${size}" height="${size}" preserveAspectRatio="xMidYMid slice" clip-path="url(#${id})"/>${ring}`
    // No photo: the page's placeholder, a silhouette on the person's warm tone.
    const tone = toneOf(person.id)
    usedTones.add(tone)
    return (
      `<g clip-path="url(#${id})"><circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r)}" fill="url(#tone${tone})"/>` +
      `<g transform="translate(${n(x)} ${n(y)}) scale(${n(size / 40)})" fill="rgba(255,232,200,0.3)"><circle cx="20" cy="15.5" r="6.5"/><path d="M8 40v-6c0-5.5 5.4-9.5 12-9.5s12 4 12 9.5v6z"/></g></g>` +
      ring
    )
  }

  function frame(node: PlacedNode, dashed: boolean, fill: string): string {
    return `<rect x="${n(node.x + 0.5)}" y="${n(node.y + 0.5)}" width="${n(node.w - 1)}" height="${n(node.h - 1)}" rx="${box.radius - 0.5}" fill="${fill}" stroke="${palette.border}"${dashed ? ' stroke-dasharray="4 3"' : ''}/>`
  }

  function stripe(node: PlacedNode, sides: FamilySide[]): string {
    const id = `s${clips++}`
    defs.push(
      `<clipPath id="${id}"><rect x="${n(node.x + 1)}" y="${n(node.y + 1)}" width="${n(node.w - 2)}" height="${n(node.h - 2)}" rx="8"/></clipPath>`,
    )
    const h = (node.h - 2) / sides.length
    const bands = sides.map(
      (side, i) =>
        `<rect x="${n(node.x + 1)}" y="${n(node.y + 1 + i * h)}" width="${box.stripe}" height="${n(h)}" fill="${palette.sides[side]}"/>`,
    )
    return `<g clip-path="url(#${id})">${bands.join('')}</g>`
  }

  /** A card's lines; the third item overrides the line's type (the "unknown" surname). */
  function lines(person: TreePerson): [Line, string, Partial<LineType>?][] {
    const shows = (field: CardLook['fields'][number]) => look.fields.includes(field)
    const out: [Line, string, Partial<LineType>?][] = [['given', givenName(person)]]
    if (shows('patronymic') && person.given && person.patronymic)
      out.push(['patronymic', person.patronymic])
    out.push(['surname', nodeSurname(person), surnameUnknown(person) ? PLACEHOLDER : undefined])
    // The relation line keeps its row when it is empty (the Home person, no connection).
    if (shows('relation') || shows('distance')) out.push(['kin', cardKin(person, look.fields)])
    out.push(['years', cardYears(person, look, today)])
    const city = shows('city') ? (person.city?.name ?? '') : ''
    if (city) out.push(['city', city])
    return out
  }

  /** A card's lines from `top` down; on two rows the years break as the page breaks them. */
  function cardText(
    person: TreePerson,
    m: CardMetrics,
    x: number,
    top: number,
    width: number,
    anchor: 'start' | 'middle',
  ): string[] {
    const out: string[] = []
    let y = top
    for (const [line, content, own] of lines(person)) {
      const kind = { ...type[line], ...own }
      if (line === 'years' && yearsLines === 2) {
        const font = fontOf(kind.size, kind.weight)
        const [first, second] = yearsRows(content, font, width, measure)
        if (first) out.push(text(first, x, y, kind, width, anchor))
        const next = { ...kind, height: YEARS_WRAP, top: 0 }
        if (second) out.push(text(second, x, y + kind.height, next, width, anchor))
        y += kind.height + YEARS_WRAP
        continue
      }
      if (content) out.push(text(content, x, y, kind, width, anchor))
      y += type[line].height + (line === 'surname' ? m.nameGap : 0)
    }
    return out
  }

  function personCard(node: PlacedNode, person: TreePerson, m: CardMetrics): string {
    const parts = [frame(node, false, palette.card)]
    const sides = sideMap?.get(person.id)
    if (sides?.length) parts.push(stripe(node, sides))
    const size = m.portrait
    if (look.style === 'top') {
      const top = node.y + 1 + box.topPad
      parts.push(portrait(person, node.x + node.w / 2 - size / 2, top, size))
      const width = node.w - 2 - box.topSide * 2
      parts.push(
        ...cardText(person, m, node.x + node.w / 2, top + size + box.topGap, width, 'middle'),
      )
    } else {
      const left = node.x + 1 + box.left
      parts.push(portrait(person, left, node.y + (node.h - size) / 2, size))
      const x = left + size + box.gap
      const width = node.x + node.w - 1 - box.right - x
      parts.push(...cardText(person, m, x, node.y + (node.h - m.text) / 2, width, 'start'))
    }
    return `<g class="card" data-person="${escape(person.id)}">${parts.join('')}</g>`
  }

  /** Where the person's own card is, seen from a reference to them (as on the page). */
  function refHint(node: PlacedNode): string {
    const real = node.personId ? layout.personNode.get(node.personId) : undefined
    if (!real) return 'elsewhere'
    if (real.y < node.y) return 'see above'
    if (real.y > node.y) return 'see below'
    return real.x < node.x ? 'see left' : 'see right'
  }

  function refCard(node: PlacedNode, person: TreePerson): string {
    const markFont = fontOf(15, 400)
    const markW = measure('↗', markFont)
    const left = node.x + 1 + box.left
    const x = left + markW + 6
    const width = node.x + node.w - 1 - box.right - x
    const given = type.given
    const hint = type.years
    const y = node.y + (node.h - given.height - hint.height) / 2
    return (
      `<g class="ref" data-person="${escape(person.id)}">${frame(node, true, 'none')}` +
      text(
        '↗',
        left,
        node.y + (node.h - 18) / 2,
        { size: 15, weight: 400, height: 18, top: 0, tone: 'text' },
        Number.POSITIVE_INFINITY,
        'start',
        palette.accent,
      ) +
      text(givenName(person), x, y, given, width, 'start', palette.muted) +
      text(refHint(node), x, y + given.height, hint, width) +
      '</g>'
    )
  }

  for (const node of layout.nodes) {
    const person = node.personId ? people.get(node.personId) : undefined
    if (!person) continue
    if (node.kind === 'person') body.push(personCard(node, person, metrics))
    else if (node.kind === 'ref') body.push(refCard(node, person))
  }

  for (const tone of usedTones) {
    const [from, to] = TONES[tone]!
    defs.push(
      `<linearGradient id="tone${tone}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient>`,
    )
  }

  // -- the title and the sheet ------------------------------------------------------------
  const focus = tree.focus_id ? people.get(tree.focus_id) : undefined
  const title = `${focus ? focus.display_name : 'Family'} — family tree, ${longDate(today)}`
  const titleFont = fontOf(TITLE.size, TITLE.weight)
  const titleW = measure(title, titleFont)
  const b = layout.bounds
  const treeW = b.maxX - b.minX
  const sheet = sheetSize(layout)
  const width = Math.max(sheet.width, Math.ceil(titleW + MARGIN * 2))
  const height = sheet.height
  // The tree centred under the title when the title is the wider.
  const originX = b.minX - MARGIN - (width - MARGIN * 2 - treeW) / 2
  const originY = b.minY - MARGIN - TITLE.height - TITLE.gap
  const titleLine = {
    size: TITLE.size,
    weight: TITLE.weight,
    height: TITLE.height,
    top: 0,
    tone: 'text' as const,
  }

  const svg = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="${n(originX)} ${n(originY)} ${width} ${height}" font-family="${escape(family)}">`,
    `<title>${escape(title)}</title>`,
    defs.length ? `<defs>${defs.join('')}</defs>` : '',
    `<rect x="${n(originX)}" y="${n(originY)}" width="${width}" height="${height}" fill="${palette.background}"/>`,
    text(title, originX + MARGIN, originY + MARGIN, titleLine, Number.POSITIVE_INFINITY),
    ...body.filter(Boolean),
    '</svg>',
  ].join('')
  return { svg, width, height }
}
