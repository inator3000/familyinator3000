import { describe, expect, it } from 'vitest'
import {
  type AvatarSize,
  type CardField,
  type CardLook,
  type CardStyle,
  cardAge,
  cardLayoutOptions,
  cardMetrics,
} from '../../src/lib/treeCards'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  type TreeInput,
} from '../../src/lib/treeLayout'
import lysenkoAll from '../fixtures/lysenko-taras-all-3-2.json'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'
import pedigree from '../fixtures/stress-pedigree-6.json'
import threeMarriages from '../fixtures/stress-three-marriages.json'
import { fuzzWindow, layoutViolations } from '../support/treeFuzz'

const TODAY = '2026-10-21'
const date = (earliest: string | null, latest: string | null) => ({ date: { earliest, latest } })
const person = (fields: Partial<Parameters<typeof cardAge>[0]>) => ({
  living: false,
  approx: false,
  age: null,
  age_at_death: null,
  birth: null,
  death: null,
  ...fields,
})

describe('the age on a card', () => {
  it('takes the exact age the API gives, living or dead', () => {
    expect(cardAge(person({ living: true, age: 32 }), TODAY)).toBe('32')
    expect(cardAge(person({ age_at_death: 76 }), TODAY)).toBe('76')
  })

  it('reckons the age of a bare year, which the API leaves out', () => {
    // 1911–1985: 74, as the years read.
    const dead = person({
      birth: date('1911-01-01', '1911-12-31'),
      death: date('1985-01-01', '1985-12-31'),
    })
    expect(cardAge(dead, TODAY)).toBe('74')
    // b. 1972, living, on 21 October 2026: 54.
    const living = person({ living: true, birth: date('1972-01-01', '1972-12-31') })
    expect(cardAge(living, TODAY)).toBe('54')
    // A full birth date that has not come round this year yet.
    const born = person({ living: true, birth: date('1972-11-30', '1972-11-30') })
    expect(cardAge(born, TODAY)).toBe('53')
  })

  it('marks an age from an approximate date with "~"', () => {
    // abt. 1890–1933
    const approx = person({
      approx: true,
      birth: date('1885-01-01', '1895-12-31'),
      death: date('1933-01-01', '1933-12-31'),
    })
    expect(cardAge(approx, TODAY)).toBe('~43')
    const living = person({ living: true, approx: true, birth: date('1967-01-01', '1977-12-31') })
    expect(cardAge(living, TODAY)).toBe('~54')
  })

  it('shows nothing when the age is unknown', () => {
    // No dates; the dead without a death date; an open date ("bef. 1920"); a vague one.
    expect(cardAge(person({ living: true }), TODAY)).toBe('')
    expect(cardAge(person({ birth: date('1911-01-01', '1911-12-31') }), TODAY)).toBe('')
    const open = person({
      approx: true,
      birth: date('1855-01-01', '1865-12-31'),
      death: date(null, '1919-12-31'),
    })
    expect(cardAge(open, TODAY)).toBe('')
    const vague = person({
      approx: true,
      birth: date('1800-01-01', '1850-12-31'),
      death: date('1900-01-01', '1900-12-31'),
    })
    expect(cardAge(vague, TODAY)).toBe('')
  })
})

const STYLES: CardStyle[] = ['side', 'top']
const SIZES: AvatarSize[] = ['small', 'medium', 'large']
// Age shares the years line; relation and distance have no line yet.
const FIELD_SETS: CardField[][] = [
  [],
  ['patronymic'],
  ['city'],
  ['patronymic', 'age', 'city'],
  ['patronymic', 'age', 'city', 'relation', 'distance'],
]
const LOOKS: CardLook[] = STYLES.flatMap((style) =>
  SIZES.flatMap((avatar) => FIELD_SETS.map((fields) => ({ style, avatar, fields }))),
)
const DEVICES = [
  ['desktop', DESKTOP_LAYOUT, false],
  ['compact', COMPACT_LAYOUT, true],
] as const
const name = (look: CardLook) => `${look.style}/${look.avatar}/${look.fields.join('+') || 'none'}`

describe('card sizes', () => {
  it('keeps the card before the settings for small photos on the left, taller by the name’s gap', () => {
    // 140 × 60 (116 × 52 on a phone), and the gap before the years: 4 px (3 on a phone).
    const look: CardLook = { style: 'side', avatar: 'small', fields: [] }
    const size = (compact: boolean) => {
      const { nodeW, nodeH, portrait } = cardMetrics(look, compact)
      return { nodeW, nodeH, portrait }
    }
    expect(size(false)).toEqual({ nodeW: 140, nodeH: 64, portrait: 28 })
    expect(size(true)).toEqual({ nodeW: 116, nodeH: 55, portrait: 24 })
  })

  it('sets the name apart from the facts under it: every card grows by the gap', () => {
    // The cards with the relation line before the gap (Misaka 18847: the surname and the
    // relation under it read as one block), photo left and on top, small and large photos.
    const before = {
      desktop: { side: 73, top: 106, sideAll: 100, topAll: 161 },
      compact: { side: 64, top: 94, sideAll: 89, topAll: 139 },
    }
    const gap = { desktop: 4, compact: 3 }
    const all: CardField[] = ['patronymic', 'age', 'city', 'relation', 'distance']
    for (const [device, , compact] of DEVICES) {
      const height = (style: CardStyle, avatar: AvatarSize, fields: CardField[]) =>
        cardMetrics({ style, avatar, fields }, compact).nodeH
      expect(height('side', 'small', ['relation']), device).toBe(before[device].side + gap[device])
      expect(height('top', 'small', ['relation']), device).toBe(before[device].top + gap[device])
      expect(height('side', 'large', all), device).toBe(before[device].sideAll + gap[device])
      expect(height('top', 'large', all), device).toBe(before[device].topAll + gap[device])
      // The marks' row still holds the bottom line only: the years, or the city under them.
      const beside = (fields: CardField[]) =>
        cardMetrics({ style: 'side', avatar: 'small', fields }, compact).besideMarks
      expect(beside(['relation']), device).toEqual(['years'])
      expect(beside(all), device).toEqual(['city'])
      expect(
        cardMetrics({ style: 'side', avatar: 'large', fields: all }, compact).besideMarks,
      ).toEqual(['city'])
    }
  })

  it('grows every card by the years’ second row when a lifespan needs one, photo left or on top', () => {
    for (const compact of [false, true]) {
      for (const look of [
        { style: 'side', avatar: 'small', fields: ['patronymic'] },
        { style: 'top', avatar: 'large', fields: ['patronymic', 'age', 'city'] },
      ] as CardLook[]) {
        const one = cardMetrics(look, compact)
        const two = cardMetrics(look, compact, 2)
        expect(two.nodeH - one.nodeH, name(look)).toBe(12)
        expect(two.nodeW, name(look)).toBe(one.nodeW)
      }
      // The two rows of years are the bottom line beside the marks.
      expect(
        cardMetrics({ style: 'side', avatar: 'small', fields: ['patronymic'] }, compact, 2)
          .besideMarks,
      ).toEqual(['years'])
    }
  })

  it('ends only the lines in the marks’ row short of them, so the age before them reads whole', () => {
    for (const compact of [false, true]) {
      const beside = (look: CardLook) => cardMetrics(look, compact).besideMarks
      // The bottom line shares the row: the years, or the city under them.
      expect(beside({ style: 'side', avatar: 'small', fields: ['age'] })).toEqual(['years'])
      expect(
        beside({ style: 'side', avatar: 'small', fields: ['patronymic', 'age', 'city'] }),
      ).toEqual(['city'])
      // Photo on top: the marks are up by the photo.
      expect(beside({ style: 'top', avatar: 'small', fields: ['age', 'city'] })).toEqual([])
    }
  })

  it('keeps all three marks clear of a photo on top, at every photo size', () => {
    // No source, conflict and living in a row (11 + 3 + 12 + 3 + 7 px; the phone's "!" is 11),
    // 6 px inside the card's 1 px border (5 on a phone), and 1 px more to the photo.
    const room = { false: 6 + 36 + 2, true: 5 + 35 + 2 }
    for (const compact of [false, true]) {
      const small = cardMetrics({ style: 'top', avatar: 'small', fields: [] }, compact).nodeW
      for (const avatar of SIZES) {
        const { nodeW, portrait } = cardMetrics({ style: 'top', avatar, fields: [] }, compact)
        const label = `${avatar} ${compact ? 'phone' : 'desktop'}`
        expect((nodeW - portrait) / 2, label).toBeGreaterThanOrEqual(room[`${compact}`])
        // A photo that leaves the marks clear on the small photo's card keeps that card's width.
        if (portrait + room[`${compact}`] * 2 <= small) expect(nodeW, label).toBe(small)
      }
    }
  })

  it('makes every card of a tree the size its look asks for, a line per field switched on', () => {
    for (const [device, base, compact] of DEVICES) {
      for (const look of LOOKS) {
        const { nodeW, nodeH, portrait } = cardMetrics(look, compact)
        const layout = layoutTree(
          mykola as unknown as TreeInput,
          cardLayoutOptions(base, look, compact),
        )
        const people = layout.nodes.filter((node) => node.kind === 'person')
        expect(
          people.every((node) => node.w === nodeW && node.h === nodeH),
          `${device} ${name(look)}`,
        ).toBe(true)
        // The photo and a little padding always fit.
        expect(nodeH, `${device} ${name(look)}`).toBeGreaterThanOrEqual(portrait + 14)
      }
      const plain = cardMetrics({ style: 'side', avatar: 'small', fields: [] }, compact).nodeH
      const one = cardMetrics(
        { style: 'side', avatar: 'small', fields: ['patronymic'] },
        compact,
      ).nodeH
      const two = cardMetrics(
        { style: 'side', avatar: 'small', fields: ['patronymic', 'city'] },
        compact,
      ).nodeH
      const aged = cardMetrics({ style: 'side', avatar: 'small', fields: ['age'] }, compact).nodeH
      expect(one).toBeGreaterThan(plain)
      expect(two).toBeGreaterThan(one)
      expect(aged).toBe(plain)
    }
  })

  it('lays out every style, photo size and set of lines with no card over another', () => {
    const trees = [mykola, lysenkoAll, pedigree, threeMarriages] as unknown as TreeInput[]
    for (let seed = 1; seed <= 60; seed++) trees.push(fuzzWindow(seed).tree)
    const found: string[] = []
    for (const [device, base, compact] of DEVICES) {
      for (const look of LOOKS) {
        const options = cardLayoutOptions(base, look, compact)
        for (const [i, tree] of trees.entries()) {
          for (const newerOnTop of [false, true]) {
            const layout = layoutTree(tree, options, { newerOnTop })
            for (const violation of layoutViolations(tree, layout, options))
              found.push(
                `${device} ${name(look)} tree ${i} newer on top ${newerOnTop}: ${violation}`,
              )
          }
        }
        if (found.length > 10) break
      }
    }
    expect(found.slice(0, 10)).toEqual([])
  }, 60_000)
})
