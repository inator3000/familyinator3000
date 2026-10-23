import { describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import type { CardLook } from '../../src/lib/treeCards'
import {
  buildTreeSvg,
  exportFileName,
  exportLayout,
  exportYearsLines,
  LIGHT_PALETTE,
  type Measure,
  PNG_MAX_PIXELS,
  PNG_MAX_SIDE,
  pngScale,
  type TreeExportInput,
} from '../../src/lib/treeExport'
import { cardLayoutOptions } from '../../src/lib/treeCards'
import { DESKTOP_LAYOUT, layoutTree } from '../../src/lib/treeLayout'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'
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

  it("hops crossing lines with the page's roomier bridges, clear of the line they jump", () => {
    const { doc } = build()
    const d = Array.from(doc.querySelectorAll('g.wires path'))
      .map((path) => path.getAttribute('d') ?? '')
      .join('')
    const arcs = [...d.matchAll(/A([\d.]+) ([\d.]+) 0 0 1/g)].map((m) => [
      Number(m[1]),
      Number(m[2]),
    ])
    expect(arcs.length).toBeGreaterThan(0)
    // Each foot 8 px from the crossing (6.5 px clear of its 1.5 px stroke), as high as before.
    for (const [rx, ry] of arcs) {
      expect(rx).toBeGreaterThanOrEqual(DESKTOP_LAYOUT.jump)
      expect(ry).toBe(DESKTOP_LAYOUT.jump)
    }
    expect(arcs.filter(([rx]) => rx - 1.5 >= 6).length).toBeGreaterThan(arcs.length / 2)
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

  it("writes the card's lines in the page's order: name, patronymic, surname, years with the age, city", () => {
    const kovalenko = structuredClone(mykola) as unknown as Tree
    const focus = kovalenko.people.find((person) => person.id === kovalenko.focus_id)!
    focus.city = { name: 'Полтава', place_id: null, source: 'residence' }
    const look: CardLook = { fields: ['patronymic', 'age', 'city'], avatar: 'small', style: 'side' }
    const { doc } = build({ tree: kovalenko, look })
    const card = doc.querySelector(`g.card[data-person="${focus.id}"]`)!
    expect(texts(card)).toEqual(['Mykola', 'Petrovych', 'Kovalenko', '1921–1998 (76)', 'Полтава'])
    // The same lines on a photo-on-top card.
    const top = build({ tree: kovalenko, look: { ...look, style: 'top' } }).doc
    expect(texts(top.querySelector(`g.card[data-person="${focus.id}"]`)!)).toEqual(texts(card))
  })

  it('draws the surname in the name’s colour and the facts a gap below it, as the page does', () => {
    const kovalenko = structuredClone(mykola) as unknown as Tree
    const focus = kovalenko.people.find((person) => person.id === kovalenko.focus_id)!
    focus.kinship = { name: 'grandfather', coefficient: '1/4', blood: true }
    focus.city = { name: 'Полтава', place_id: null, source: 'residence' }
    const fields: CardLook['fields'] = ['patronymic', 'age', 'city', 'relation', 'distance']
    // Before the gap the relation's baseline sat 12.95 px under the surname's (12.14 on a
    // phone), and the years' 13.45 px under it with the relation line off (13.14 on a phone).
    const before = { false: { kin: 12.95, years: 13.45 }, true: { kin: 12.14, years: 13.14 } }
    const gap = { false: 4, true: 3 }
    for (const compact of [false, true]) {
      for (const style of ['side', 'top'] as const) {
        const draw = (look: CardLook) => {
          const { doc, input } = build({
            tree: kovalenko,
            look,
            compact,
            layout: exportLayout(kovalenko, look, { compact, newerOnTop: false }),
          })
          const card = doc.querySelector(`g.card[data-person="${focus.id}"]`)!
          const node = input.layout.personNode.get(focus.id)!
          const lines = Array.from(card.querySelectorAll('text'))
          return { node, lines, y: (i: number) => Number(lines[i]!.getAttribute('y')) }
        }
        const label = `${style} ${compact ? 'phone' : 'desktop'}`
        const { node, lines, y } = draw({ fields, avatar: 'large', style })
        // (The stand-in measure cuts the relation on the phone's narrower card.)
        const shown = lines.map((line) => line.textContent ?? '')
        expect([...shown.slice(0, 3), ...shown.slice(4)], label).toEqual([
          'Mykola',
          'Petrovych',
          'Kovalenko',
          '1921–1998 (76)',
          'Полтава',
        ])
        expect(shown[3]!.startsWith('grandfather ·'), label).toBe(true)
        const fill = lines.map((line) => line.getAttribute('fill'))
        expect(fill.slice(0, 3), label).toEqual(Array(3).fill(LIGHT_PALETTE.text))
        expect(fill[3], label).toBe(LIGHT_PALETTE.muted)
        // Top to bottom, and the facts start lower by the gap.
        expect(
          lines.every((_, i) => i === 0 || y(i) > y(i - 1)),
          label,
        ).toBe(true)
        expect(y(3) - y(2), label).toBeCloseTo(before[`${compact}`].kin + gap[`${compact}`], 2)
        // The card grew with it: the last line stays inside its border.
        expect(y(5), label).toBeLessThan(node.y + node.h - 4)
        // A card without a surname keeps the "unknown" placeholder muted, not a name.
        const nameless = structuredClone(kovalenko)
        const plain = nameless.people.find((person) => person.id === focus.id)!
        plain.surname = null
        plain.birth_surname = null
        const look: CardLook = { fields, avatar: 'large', style }
        const unknown = build({
          tree: nameless,
          look,
          compact,
          layout: exportLayout(nameless, look, { compact, newerOnTop: false }),
        }).doc.querySelectorAll(`g.card[data-person="${focus.id}"] text`)[2]!
        expect([unknown.textContent, unknown.getAttribute('fill')], label).toEqual([
          'unknown',
          LIGHT_PALETTE.muted,
        ])
        // With only the years under the name, the gap sits before them.
        const bare = draw({ fields: [], avatar: 'small', style })
        expect(bare.y(2) - bare.y(1), label).toBeCloseTo(
          before[`${compact}`].years + gap[`${compact}`],
          2,
        )
      }
    }
  })

  it('draws the surname as heavy as the patronymic and the "unknown" placeholder lighter, as the page does', () => {
    // Misaka's «C» (19067): the surname like the patronymic; the placeholder stays as it was.
    const kovalenko = structuredClone(mykola) as unknown as Tree
    const focus = kovalenko.people.find((person) => person.id === kovalenko.focus_id)!
    const nameless = structuredClone(kovalenko)
    const plain = nameless.people.find((person) => person.id === focus.id)!
    plain.surname = null
    plain.birth_surname = null
    const weight = (line: Element) => line.getAttribute('font-weight') ?? '400'
    for (const compact of [false, true]) {
      for (const style of ['side', 'top'] as const) {
        const label = `${style} ${compact ? 'phone' : 'desktop'}`
        const look: CardLook = { fields: ['patronymic'], avatar: 'small', style }
        const lines = (people: Tree) =>
          Array.from(
            build({
              tree: people,
              look,
              compact,
              layout: exportLayout(people, look, { compact, newerOnTop: false }),
            }).doc.querySelectorAll(`g.card[data-person="${focus.id}"] text`),
          )
        const [given, patronymic, surname] = lines(kovalenko)
        expect([given!.textContent, patronymic!.textContent, surname!.textContent]).toEqual([
          'Mykola',
          'Petrovych',
          'Kovalenko',
        ])
        expect(weight(surname!), label).toBe(weight(patronymic!))
        expect(weight(surname!), label).not.toBe(weight(given!))
        const unknown = lines(nameless)[2]!
        expect(unknown.textContent, label).toBe('unknown')
        expect(Number(weight(unknown)), label).toBeLessThan(Number(weight(surname!)))
      }
    }
  })

  it('writes the relation line under the surname, kept empty where there is no relation', () => {
    const kovalenko = structuredClone(mykola) as unknown as Tree
    const focus = kovalenko.people.find((person) => person.id === kovalenko.focus_id)!
    const wife = kovalenko.people.find((person) => person.given === 'Hanna')!
    focus.kinship = { name: 'grandfather', coefficient: '1/4', blood: true }
    wife.kinship = null
    const look: CardLook = { fields: ['relation', 'distance'], avatar: 'small', style: 'side' }
    const { doc } = build({ tree: kovalenko, look })
    const card = (personId: string) => doc.querySelector(`g.card[data-person="${personId}"]`)!
    expect(texts(card(focus.id))).toEqual(['Mykola', 'Kovalenko', 'grandfather · 1/4', '1921–1998'])
    expect(texts(card(wife.id))).not.toContain('')
    // Either toggle alone draws its part.
    const only = (field: 'relation' | 'distance') =>
      texts(
        build({ tree: kovalenko, look: { ...look, fields: [field] } }).doc.querySelector(
          `g.card[data-person="${focus.id}"]`,
        )!,
      )
    expect(only('distance')).toEqual(['Mykola', 'Kovalenko', '1/4', '1921–1998'])
    expect(only('relation')).toEqual(['Mykola', 'Kovalenko', 'grandfather', '1921–1998'])
    // With neither toggle on there is no relation row: the years come one row higher.
    const off = build({ tree: kovalenko, look: { ...look, fields: [] } }).doc
    const gap = (root: Document) => {
      const ys = Array.from(root.querySelectorAll(`g.card[data-person="${focus.id}"] text`)).map(
        (node) => Number(node.getAttribute('y')),
      )
      return ys[ys.length - 1]! - ys[1]!
    }
    expect(texts(off.querySelector(`g.card[data-person="${focus.id}"]`)!)).toEqual([
      'Mykola',
      'Kovalenko',
      '1921–1998',
    ])
    expect(gap(doc) - gap(off)).toBeCloseTo(13, 6)
    // The years sit at the same height on both cards of the row.
    const yearsY = (personId: string) => {
      const all = Array.from(card(personId).querySelectorAll('text'))
      return all[all.length - 1]!.getAttribute('y')
    }
    expect(yearsY(wife.id)).toBe(yearsY(focus.id))
  })

  it('keeps a name with markup characters as text, in a file that parses', () => {
    const marked = structuredClone(tree)
    const taras = marked.people.find((person) => person.id === marked.focus_id)!
    taras.given = 'Анна "<&>"'
    taras.display_name = 'Анна "<&>" Lysenko'
    const { doc } = build({ tree: marked })
    expect(doc.querySelector('parsererror')).toBeNull()
    expect(texts(doc.querySelector(`g.card[data-person="${taras.id}"]`)!)[0]).toBe('Анна "<&>"')
    expect(doc.querySelector('title')!.textContent).toBe(
      'Анна "<&>" Lysenko — family tree, 21 October 2026',
    )
  })

  it('leaves out characters XML forbids, so a value stored before the API refused them still gives a file that parses', () => {
    const marked = structuredClone(tree)
    const taras = marked.people.find((person) => person.id === marked.focus_id)!
    taras.given = 'A\u0001B <&>'
    taras.display_name = 'A\u0001B <&>\uFFFE Lysenko\u001F'
    const { doc, svg } = build({ tree: marked })
    expect(doc.querySelector('parsererror')).toBeNull()
    // XML 1.0's Char production: what a strict parser (a browser, Inkscape) accepts.
    expect(svg).not.toMatch(/[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/u)
    expect(texts(doc.querySelector(`g.card[data-person="${taras.id}"]`)!)[0]).toBe('AB <&>')
    expect(doc.querySelector('title')!.textContent).toBe(
      'AB <&> Lysenko — family tree, 21 October 2026',
    )
  })

  it('draws a family-side stripe only when the sides are on', () => {
    expect(build({ sides: false }).svg).not.toContain(LIGHT_PALETTE.sides.paternal)
    const on = build({ sides: true }).svg
    expect(on).toContain(LIGHT_PALETTE.sides.paternal)
  })
})

/** WCAG 2.2 relative luminance and contrast ratio. */
function contrast(a: string, b: string): number {
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = Number.parseInt(hex.slice(i, i + 2), 16) / 255
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
  }
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi! + 0.05) / (lo! + 0.05)
}

describe('tree export: the years', () => {
  /** The lysenko tree with the focus's lifespan as the server writes it. */
  const withFocusYears = (lifespan: string) =>
    ({
      ...tree,
      people: tree.people.map((person) =>
        person.id === tree.focus_id ? { ...person, lifespan } : person,
      ),
    }) as Tree
  const focusCard = (doc: Document) => doc.querySelector(`g.card[data-person="${tree.focus_id}"]`)!

  it('keeps one row while every lifespan fits, as the page does', () => {
    expect(exportYearsLines(tree, LOOK, { compact: false, measure, today: TODAY })).toBe(1)
  })

  it('gives every card a second row for a lifespan too wide for one, broken after the dash', () => {
    const long = withFocusYears('calc. 1799/1801–bef. 1852')
    const yearsLines = exportYearsLines(long, LOOK, { compact: false, measure, today: TODAY })
    expect(yearsLines).toBe(2)
    const layout = exportLayout(long, LOOK, { compact: false, newerOnTop: false, yearsLines })
    const { doc } = build({ tree: long, layout, yearsLines })
    const lines = texts(focusCard(doc))
    expect(lines).toContain('c.1799/1801–')
    expect(lines).toContain('<1852')
    expect(lines.join(' ')).not.toContain('…')
    // The page's cards are as tall: one more 12 px row than the one-row layout.
    const oneRow = exportLayout(long, LOOK, { compact: false, newerOnTop: false })
    const node = (l: typeof layout) => l.personNode.get(tree.focus_id!)!
    expect(node(layout).h - node(oneRow).h).toBe(12)
  })

  it('breaks before the age when the years themselves fit', () => {
    const look: CardLook = { ...LOOK, fields: ['patronymic', 'age'] }
    const long = withFocusYears('abt. 1921–bef. 1998')
    const yearsLines = exportYearsLines(long, look, { compact: true, measure, today: TODAY })
    const layout = exportLayout(long, look, { compact: true, newerOnTop: false, yearsLines })
    const { doc } = build({ tree: long, look, layout, compact: true, yearsLines })
    const lines = texts(focusCard(doc))
    const years = lines.findIndex((line) => line.startsWith('c.1921'))
    expect(lines[years]).toBe('c.1921–<1998')
    expect(lines[years + 1]).toMatch(/^\(~?\d+\)$/)
  })
})

describe('tree export: the light palette', () => {
  it('gives every family-side stripe 3:1 against the white card (WCAG 1.4.11)', () => {
    for (const [side, hue] of Object.entries(LIGHT_PALETTE.sides))
      expect(contrast(hue, LIGHT_PALETTE.card), side).toBeGreaterThanOrEqual(3)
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
    // An apostrophe is no word break, and "зг" is "zgh" (not "zh", ж), as the archive's search.
    expect(exportFileName("Мар'яна Згурська", TODAY, 'svg')).toBe(
      'family-tree-mariana-zghurska-2026-10-21.svg',
    )
    expect(exportFileName('Знам’янка', TODAY, 'svg')).toBe('family-tree-znamianka-2026-10-21.svg')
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
