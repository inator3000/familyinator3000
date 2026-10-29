import { describe, expect, it } from 'vitest'
import {
  barShape,
  chartAxis,
  decadeGroups,
  eventPeople,
  generationLabel,
  groupByGeneration,
  labelledTicks,
} from '../../src/lib/timeline'
import { lifespan, lifespanPage, timelineEvent } from '../support/timelineFixtures'

const TODAY = 2026

describe('generation groups', () => {
  it('names the generations from the focus', () => {
    expect(generationLabel(1, 'Mykola')).toBe('Parents')
    expect(generationLabel(2, 'Mykola')).toBe('Grandparents')
    expect(generationLabel(3, 'Mykola')).toBe('Great-grandparents')
    expect(generationLabel(4, 'Mykola')).toBe('2× great-grandparents')
    expect(generationLabel(0, 'Mykola')).toBe('Mykola')
    expect(generationLabel(0, '')).toBe('Focus')
    expect(generationLabel(-1, 'Mykola')).toBe('Children')
    expect(generationLabel(-2, 'Mykola')).toBe('Grandchildren')
    expect(generationLabel(-3, 'Mykola')).toBe('Great-grandchildren')
    expect(generationLabel(null, 'Mykola')).toBe('Not connected')
  })

  it('puts the oldest generation first and the not connected last, keeping the order inside', () => {
    const people = [
      lifespan('Andrii', -1, { year: 1949 }, null),
      lifespan('Stranger', null, { year: 1900 }, null),
      lifespan('Petro', 1, { year: 1890 }, { year: 1933 }),
      lifespan('Mykola', 0, { year: 1921 }, { year: 1998 }),
      lifespan('Kateryna', 1, { year: 1895 }, { year: 1971 }),
      lifespan('Hryhorii', 2, { year: 1860 }, { year: 1920 }),
    ]
    const groups = groupByGeneration(people)
    expect(groups.map((group) => group.generation)).toEqual([2, 1, 0, -1, null])
    expect(groups[1]!.people.map((row) => row.person.given)).toEqual(['Petro', 'Kateryna'])
  })
})

describe('bar ends', () => {
  it('reads exact, approximate and conflicting ends', () => {
    const shape = barShape(
      lifespan('Mykola', 0, { year: 1921, conflict: true }, { year: 1998, approx: true }),
      TODAY,
    )
    expect(shape).toEqual({ from: 1921, to: 1998, start: 'conflict', end: 'approx' })
    // A conflict outranks "approximate" on the same end.
    expect(
      barShape(lifespan('X', 0, { year: 1900, approx: true, conflict: true }, null), TODAY)?.start,
    ).toBe('conflict')
  })

  it('runs the living on to today, open past it', () => {
    const shape = barShape(lifespan('Andrii', 0, { year: 1994 }, null, { living: true }), TODAY)
    expect(shape).toEqual({ from: 1994, to: TODAY, start: 'exact', end: 'open' })
  })

  it('draws an unknown end as a short stub, never past today', () => {
    expect(barShape(lifespan('Paraskeviia', 2, { year: 1865 }, null), TODAY)).toEqual({
      from: 1865,
      to: 1877,
      start: 'exact',
      end: 'unknown',
    })
    expect(barShape(lifespan('Late', 0, { year: 2020 }, null), TODAY)?.to).toBe(TODAY)
    expect(barShape(lifespan('Only death', 1, null, { year: 1920 }), TODAY)).toEqual({
      from: 1908,
      to: 1920,
      start: 'unknown',
      end: 'exact',
    })
  })

  it('has no bar without any year', () => {
    expect(barShape(lifespan('Mariia', 2, null, null), TODAY)).toBeNull()
  })
})

describe('the year axis', () => {
  it('runs from a decade before the earliest start to today, with decade ticks', () => {
    const axis = chartAxis(
      lifespanPage(null, [
        lifespan('Hryhorii', 2, { year: 1862, approx: true }, { year: 1920 }),
        lifespan('Andrii', 0, { year: 1994 }, null, { living: true }),
      ]),
      TODAY,
    )
    expect(axis.from).toBe(1850)
    expect(axis.today).toBe(TODAY)
    expect(axis.to).toBeGreaterThan(TODAY)
    expect(axis.ticks[0]).toBe(1850)
    expect(axis.ticks.at(-1)).toBe(2020)
    expect(axis.ticks.every((tick) => tick % 10 === 0)).toBe(true)
  })

  it('counts a stub before a known death and keeps a minimum span', () => {
    expect(
      chartAxis(lifespanPage(null, [lifespan('Only death', 1, null, { year: 1920 })]), TODAY).from,
    ).toBe(1900)
    expect(
      chartAxis(lifespanPage(null, [lifespan('Baby', 0, { year: 2024 }, null)]), TODAY).from,
    ).toBe(1960)
    expect(chartAxis(lifespanPage(null, []), TODAY).from).toBe(1960)
  })
})

describe('tick labels', () => {
  const axis = chartAxis(
    lifespanPage(null, [lifespan('Hryhorii', 2, { year: 1862 }, { year: 1920 })]),
    TODAY,
  )

  it('leaves out a label that would crowd "today" or stick out of the start', () => {
    // 1280 px: about 52 px a decade.
    const desktop = labelledTicks(axis, 5.2)
    expect(desktop[0]).toBe(1860)
    expect(desktop.at(-1)).toBe(2010)
    expect(axis.ticks[0]).toBe(1850)
    expect(axis.ticks.at(-1)).toBe(2020)
  })

  it('keeps every label in between', () => {
    const labels = labelledTicks(axis, 5.2)
    expect(labels).toEqual([
      1860, 1870, 1880, 1890, 1900, 1910, 1920, 1930, 1940, 1950, 1960, 1970, 1980, 1990, 2000,
      2010,
    ])
    // Tighter: 2010 would come within 32 px of "today" too.
    expect(labelledTicks(axis, 4.5).at(-1)).toBe(2000)
  })
})

describe('the event list', () => {
  it('groups by decade in the list order, undated last as "No date"', () => {
    const groups = decadeGroups([
      timelineEvent(1921),
      timelineEvent(null),
      timelineEvent(1926),
      timelineEvent(1933),
      timelineEvent(1930),
    ])
    expect(groups.map((group) => [group.label, group.events.length])).toEqual([
      ['1920s', 2],
      ['1930s', 2],
      ['No date', 1],
    ])
  })

  // Rei r1 (#96): «bef. 1960» falls in 1959 on the server; newest first it comes after the
  // 1959 events, and its decade must not pull it back above them.
  it("files an event under the decade of the server's year, newest first too", () => {
    const march = timelineEvent(1960)
    const may = timelineEvent(1959)
    const before = timelineEvent(1960, { list_year: 1959 })
    const groups = decadeGroups([march, may, before])
    expect(groups.map((group) => [group.label, group.events.map((event) => event.id)])).toEqual([
      ['1960s', [march.id]],
      ['1950s', [may.id, before.id]],
    ])
  })

  it('lists the principals before witnesses and godparents', () => {
    const participant = (name: string, role: string, position: number) => ({
      display_name: name,
      role,
      position,
      person_id: null,
      family_id: null,
      preferred: true,
    })
    const event = timelineEvent(1921, {
      participants: [
        participant('Ivan', 'godparent', 0),
        participant('Mykola', 'principal', 1),
        participant('Olena', 'witness', 2),
      ] as never,
    })
    expect(eventPeople(event).map((person) => person.display_name)).toEqual([
      'Mykola',
      'Ivan',
      'Olena',
    ])
  })
})
