import { describe, expect, it } from 'vitest'
import type { LivingDerived } from '../../src/api/contracts'
import { livingText, overrideText, type Prediction, predictLiving } from '../../src/lib/living'

const TODAY = new Date(2026, 9, 19)
const derived = (fields: Partial<LivingDerived>): LivingDerived => ({
  living: false,
  reason: 'no_dates',
  year: null,
  relative: null,
  relation: null,
  generations: null,
  ...fields,
})
const ivan = { id: 'i', display_name: 'Ivan Kovalenko' }

describe('what the records say', () => {
  it.each<[Partial<LivingDerived>, string]>([
    [{ living: true, reason: 'no_dates' }, 'Counts as living — no dates yet'],
    [{ living: true, reason: 'born_recently', year: 1952 }, 'Living — born 1952'],
    [{ reason: 'born_over_110', year: 1880 }, 'Deceased — born 1880, over 110 years ago'],
    [
      { reason: 'descendant_born', year: 1895, date: 'abt. 1890', relative: ivan, generations: 1 },
      'Deceased — child Ivan Kovalenko born abt. 1890',
    ],
    [{ reason: 'death_recorded' }, 'Deceased — death recorded'],
    [{ reason: 'death_recorded', year: 1941 }, 'Deceased — death recorded, 1941'],
    [
      { reason: 'descendant_born', year: 1895, relative: ivan, generations: 1 },
      'Deceased — child Ivan Kovalenko born 1895',
    ],
    [
      { reason: 'descendant_born', year: 1930, relative: ivan, generations: 2 },
      'Deceased — grandchild Ivan Kovalenko born 1930',
    ],
    [
      { reason: 'descendant_born', year: 1950, relative: ivan, generations: 3 },
      'Deceased — great-grandchild Ivan Kovalenko born 1950',
    ],
    [
      { reason: 'descendant_born', year: 1965, relative: ivan, generations: 4 },
      'Deceased — 2× great-grandchild Ivan Kovalenko born 1965',
    ],
    [
      { reason: 'relative_born', year: 1880, relative: ivan, relation: 'partner' },
      'Deceased — partner Ivan Kovalenko born 1880',
    ],
    [
      { reason: 'relative_born', year: 1879, relative: ivan, relation: 'sibling' },
      'Deceased — sibling Ivan Kovalenko born 1879',
    ],
  ])('%o reads “%s”', (fields, text) => {
    expect(livingText(derived(fields))).toBe(text)
  })

  it('says nothing before the backend sends a derivation', () => {
    expect(livingText(undefined)).toBe('')
  })

  it('pairs a hand-set value with what the records say', () => {
    expect(overrideText('Deceased — born 1880, over 110 years ago')).toBe(
      'Set by hand; the records say: deceased — born 1880, over 110 years ago',
    )
    expect(overrideText('Counts as living — no dates yet')).toBe(
      'Set by hand; the records say: counts as living — no dates yet',
    )
    expect(overrideText('')).toBe('Set by hand.')
  })
})

const mykola = (fields: Partial<NonNullable<Prediction['anchor']>> = {}) => ({
  display_name: 'Mykola Kovalenko',
  birth: null,
  oldest_line: null,
  ...fields,
})
const born = (year: number, latest = `${year}-12-31`) => ({
  event_id: 'e',
  place_text: null,
  date: {
    calendar: 'gregorian' as const,
    display: String(year),
    earliest: `${year}-01-01`,
    end: null,
    gedcom: String(year),
    latest,
    phrase: null,
    qualifier: 'exact' as const,
    sort_key: 0,
    start: { year, month: null, day: null },
  },
})
/** A typed birth as the server reads it: its year and the last day it can mean. */
const read = (year: number, latest: string | null = `${year}-12-31`) => ({
  ...born(year).date,
  latest,
})
const form = (fields: Partial<Prediction>): Prediction => ({
  birth: null,
  deathDate: '',
  deathPlace: '',
  relation: null,
  anchor: null,
  ...fields,
})

describe('what Auto predicts for a new person', () => {
  it.each<[string, Partial<Prediction>, string]>([
    ['nobody to go by', {}, 'Counts as living — no dates yet'],
    [
      'a death date, whatever the birth',
      { birth: read(2001), deathDate: '1941' },
      'Deceased — death date given',
    ],
    ['only a death place', { deathPlace: 'Lubny' }, 'Deceased — death place given'],
    ['born 1952', { birth: read(1952) }, 'Living — born 1952'],
    ['born 1880', { birth: read(1880) }, 'Deceased — born 1880, over 110 years ago'],
    [
      'born 14 May 1916',
      { birth: read(1916, '1916-05-14') },
      'Deceased — born 1916, over 110 years ago',
    ],
    ['born some day of 1916', { birth: read(1916) }, 'Living — born 1916'],
    ['born about 1915 (up to 1920)', { birth: read(1915, '1920-12-31') }, 'Living — born 1915'],
    [
      'born about 1905',
      { birth: read(1905, '1910-12-31') },
      'Deceased — born 1905, over 110 years ago',
    ],
    [
      'born before 1915',
      { birth: read(1915, '1914-12-31') },
      'Deceased — born 1915, over 110 years ago',
    ],
    [
      'born 1880–1885',
      { birth: read(1880, '1885-12-31') },
      'Deceased — born 1880, over 110 years ago',
    ],
    ['born 1910–1920', { birth: read(1910, '1920-12-31') }, 'Living — born 1910'],
    [
      'born after 1850: open, nothing to go by',
      { birth: read(1850, null) },
      'Counts as living — no dates yet',
    ],
    [
      'a parent of someone born 1930',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: { id: 'm', display_name: 'Mykola Kovalenko' },
            year: 1930,
            date: '1930',
            latest: '1930-12-31',
            generations: 0,
          },
        }),
      },
      'Deceased — child Mykola Kovalenko born 1930',
    ],
    [
      'a parent of someone born 1935',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: { id: 'm', display_name: 'Mykola Kovalenko' },
            year: 1935,
            date: '1935',
            latest: '1935-12-31',
            generations: 0,
          },
        }),
      },
      'Counts as living — no dates yet',
    ],
    [
      'a parent of a dateless person whose child was born 1945',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: ivan,
            year: 1945,
            date: '1945',
            latest: '1945-12-31',
            generations: 1,
          },
        }),
      },
      'Deceased — grandchild Ivan Kovalenko born 1945',
    ],
    [
      'a parent of a dateless person whose child was born 1947',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: ivan,
            year: 1947,
            date: '1947',
            latest: '1947-12-31',
            generations: 1,
          },
        }),
      },
      'Counts as living — no dates yet',
    ],
    [
      'a parent two dateless generations above a 1960 birth',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: ivan,
            year: 1960,
            date: '1960',
            latest: '1960-12-31',
            generations: 2,
          },
        }),
      },
      'Deceased — great-grandchild Ivan Kovalenko born 1960',
    ],
    [
      'a parent with a typed birth: the own birth wins',
      {
        relation: 'parent',
        birth: read(1960),
        anchor: mykola({
          oldest_line: {
            person: ivan,
            year: 1900,
            date: '1900',
            latest: '1900-12-31',
            generations: 0,
          },
        }),
      },
      'Living — born 1960',
    ],
    [
      'a partner of someone born 1900',
      { relation: 'partner', anchor: mykola({ birth: born(1900) }) },
      'Deceased — partner Mykola Kovalenko born 1900',
    ],
    [
      'a sibling of someone born 1900',
      { relation: 'sibling', anchor: mykola({ birth: born(1900) }) },
      'Deceased — sibling Mykola Kovalenko born 1900',
    ],
    [
      'a partner of someone born 1950',
      { relation: 'partner', anchor: mykola({ birth: born(1950) }) },
      'Counts as living — no dates yet',
    ],
    [
      'a parent of someone born 1 Jan 1931: 95 years by the day, not by the year',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: ivan,
            year: 1931,
            date: '1 Jan 1931',
            latest: '1931-01-01',
            generations: 0,
          },
        }),
      },
      'Deceased — child Ivan Kovalenko born 1 Jan 1931',
    ],
    [
      'a parent of someone born 20 Oct 1931: not yet 95 years',
      {
        relation: 'parent',
        anchor: mykola({
          oldest_line: {
            person: ivan,
            year: 1931,
            date: '20 Oct 1931',
            latest: '1931-10-20',
            generations: 0,
          },
        }),
      },
      'Counts as living — no dates yet',
    ],
    [
      'a child of someone born 1900',
      { relation: 'child', anchor: mykola({ birth: born(1900) }) },
      'Counts as living — no dates yet',
    ],
  ])('%s', (_, fields, text) => {
    expect(predictLiving(form(fields), TODAY)).toBe(text)
  })
})
