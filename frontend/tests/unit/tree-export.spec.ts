import { describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import type { CardLook } from '../../src/lib/treeCards'
import {
  buildTreeSvg,
  exportFileName,
  exportLayout,
  LIGHT_PALETTE,
  type Measure,
  PNG_MAX_PIXELS,
  PNG_MAX_SIDE,
  pngScale,
  type TreeExportInput,
} from '../../src/lib/treeExport'
import { cardLayoutOptions } from '../../src/lib/treeCards'
import { DESKTOP_LAYOUT, layoutTree } from '../../src/lib/treeLayout'
import lysenkoAll from '../fixtures/lysenko-taras-all-3-2.json'

const TODAY = '2026-10-21'
const tree = lysenkoAll as unknown as Tree
const LOOK: CardLook = { fields: ['patronymic'], avatar: 'small', style: 'side' }
/** A stand-in for canvas text metrics: every character 0.6 em wide. */
const measure: Measure = (text, font) => {
  const size = Number(/([\d.]+)px/.exec(font)![1])
  return Array.from(text).length * size * 0.6
}

function build(overrides: Partial<TreeExportInput> = {}) {
  const input: TreeExportInput = {
    tree,
    layout: exportLayout(overrides.tree ?? tree, overrides.look ?? LOOK, {
      compact: false,
      newerOnTop: false,
    }),
    look: LOOK,
    compact: false,
    sides: false,
    palette: LIGHT_PALETTE,
    photos: null,
    measure,
    today: TODAY,
    ...overrides,
  }
  const out = buildTreeSvg(input)
  const doc = new DOMParser().parseFromString(out.svg, 'image/svg+xml')
  return { ...out, input, doc }
}
const texts = (root: ParentNode) =>
  Array.from(root.querySelectorAll('text')).map((node) => node.textContent ?? '')

describe('tree export: the SVG', () => {
  it('draws one card per person the page draws, with their name and years', () => {
    const { doc } = build()
    const page = layoutTree(tree, cardLayoutOptions(DESKTOP_LAYOUT, LOOK, false))
    const cards = Array.from(doc.querySelectorAll('g.card'))
    expect(cards.map((card) => card.getAttribute('data-person')).sort()).toEqual(
      [...page.personNode.keys()].sort(),
    )
    const taras = cards.find((card) => card.getAttribute('data-person') === tree.focus_id)!
    expect(texts(taras)).toEqual(['Taras', 'Lysenko', 'b. 1993'])
  })

  it('draws the wires and the marriage labels', () => {
    const { doc, input } = build()
    const wires = Array.from(doc.querySelectorAll('g.wires path'))
    expect(wires.length).toBeGreaterThan(0)
    expect(wires.every((path) => /^M[\d.-]+ [\d.-]+[HV]/.test(path.getAttribute('d') ?? ''))).toBe(
      true,
    )
    const marriages = doc.querySelectorAll('g.marriage')
    expect(marriages.length).toBe(input.layout.labels.length)
    expect(marriages.length).toBeGreaterThan(0)
  })

  it('leaves out the "Add parents" slots and the "+N" pills, and no wire leads to them', () => {
    const youngest = tree.people.reduce((a, b) => (b.generation > a.generation ? b : a))
    const crowded = { ...tree, more_down: [{ person_id: youngest.id, hidden: 3 }] }
    const page = layoutTree(crowded, cardLayoutOptions(DESKTOP_LAYOUT, LOOK, false))
    // The page has both here.
    expect(page.nodes.some((node) => node.kind === 'ghost')).toBe(true)
    expect(page.nodes.some((node) => node.kind === 'pill' && node.w > 0)).toBe(true)
    const { doc, input } = build({ tree: crowded })
    const words = texts(doc)
    expect(words.some((word) => /^Add |^Parents$|^\+\d/.test(word))).toBe(false)
    expect(
      input.layout.nodes.every(
        (node) => node.kind === 'person' || node.kind === 'ref' || node.w === 0,
      ),
    ).toBe(true)
    expect(doc.querySelectorAll('g.card, g.ref').length).toBe(
      page.nodes.filter((node) => node.kind === 'person' || node.kind === 'ref').length,
    )
  })

  it('embeds the portraits it is given and draws placeholders without photos', () => {
    const first = tree.people[0]!.id
    const photo = 'data:image/jpeg;base64,AAAA'
    const on = build({ photos: new Map([[first, photo]]) }).doc
    const images = Array.from(on.querySelectorAll('image'))
    expect(images.map((image) => image.getAttribute('href'))).toEqual([photo])
    expect(images[0]!.closest('g.card')!.getAttribute('data-person')).toBe(first)
    const off = build({ photos: null }).doc
    expect(off.querySelectorAll('image').length).toBe(0)
    // Every card still has its round portrait (the placeholder).
    for (const card of Array.from(off.querySelectorAll('g.card')))
      expect(card.querySelector('circle')).not.toBeNull()
  })

  it('prints on white with dark text in the light palette', () => {
    const { doc, width, height } = build()
    const sheet = doc.querySelector('svg > rect')!
    expect(sheet.getAttribute('fill')).toBe('#ffffff')
    expect(Number(sheet.getAttribute('width'))).toBe(width)
    expect(Number(sheet.getAttribute('height'))).toBe(height)
    const name = doc.querySelector(`g.card[data-person="${tree.focus_id}"] text`)!
    expect(name.getAttribute('fill')).toBe(LIGHT_PALETTE.text)
  })

  it('titles the sheet with the focus and the date', () => {
    const { doc } = build()
    expect(doc.querySelector('title')!.textContent).toBe(
      'Taras Lysenko — family tree, 21 October 2026',
    )
    expect(texts(doc)[0]).toBe('Taras Lysenko — family tree, 21 October 2026')
  })

  it('cuts a name too long for its card with an ellipsis that fits', () => {
    const long = structuredClone(tree)
    const taras = long.people.find((person) => person.id === long.focus_id)!
    taras.given = 'Тарас-Святослав-Володимир-Остап'
    const { doc, input } = build({ tree: long })
    const node = input.layout.personNode.get(taras.id)!
    const given = doc.querySelector(`g.card[data-person="${taras.id}"] text`)!
    const shown = given.textContent!
    expect(shown.endsWith('…')).toBe(true)
    expect(taras.given.startsWith(shown.slice(0, -1))).toBe(true)
    const right = Number(given.getAttribute('x')) + measure(shown, '600 12.5px x')
    expect(right).toBeLessThanOrEqual(node.x + node.w - 9)
  })

  it('draws a family-side stripe only when the sides are on', () => {
    expect(build({ sides: false }).svg).not.toContain(LIGHT_PALETTE.sides.paternal)
    const on = build({ sides: true }).svg
    expect(on).toContain(LIGHT_PALETTE.sides.paternal)
  })
})

describe('tree export: the file', () => {
  it('names the file after the focus and the day', () => {
    expect(exportFileName('Taras Lysenko', TODAY, 'svg')).toBe(
      'family-tree-taras-lysenko-2026-10-21.svg',
    )
    // Browsers drop a file name in another script (Chromium saves it as "download").
    expect(exportFileName('Оксана (Мельник) Коваленко', TODAY, 'png')).toBe(
      'family-tree-oksana-melnyk-kovalenko-2026-10-21.png',
    )
    expect(exportFileName('Юрій Їжакевич-Щербань', TODAY, 'svg')).toBe(
      'family-tree-yurii-yizhakevych-shcherban-2026-10-21.svg',
    )
    expect(exportFileName('', TODAY, 'png')).toBe('family-tree-2026-10-21.png')
  })

  it('rasterises at 2× unless that passes ~16 MP or 16384 px a side', () => {
    expect(pngScale(1200, 800)).toBe(2)
    const big = pngScale(6000, 3000)
    expect(big).toBeLessThan(2)
    expect(6000 * big * 3000 * big).toBeLessThanOrEqual(PNG_MAX_PIXELS + 1)
    expect(6000 * big * 3000 * big).toBeGreaterThan(PNG_MAX_PIXELS * 0.99)
    const wide = pngScale(40000, 400)
    expect(40000 * wide).toBeLessThanOrEqual(PNG_MAX_SIDE)
  })
})
