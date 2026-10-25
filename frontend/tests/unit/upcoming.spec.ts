import { describe, expect, it } from 'vitest'
import { dayTitle } from '../../src/lib/upcoming'

// The Timeline's Upcoming groups: a day's or a month's title, the year only once it is not
// this one and the day is not «Tomorrow».
describe('dayTitle', () => {
  const day = (on: string, in_days: number, month_only = false) => ({ on, in_days, month_only })

  it('says Tomorrow without a year on 31 December (Rei r1 on #134)', () => {
    expect(dayTitle(day('2027-01-01', 1), '2026-12-31')).toBe('Tomorrow')
  })

  it('adds the year to a later day in another year', () => {
    expect(dayTitle(day('2027-01-02', 2), '2026-12-31')).toBe('Sat 2 Jan 2027')
    expect(dayTitle(day('2026-12-30', 2), '2026-12-28')).toBe('Wed 30 Dec')
  })

  it('names a month without a day, with its year once that is not this one', () => {
    expect(dayTitle(day('2026-12-01', 0, true), '2026-12-31')).toBe('This month, day unknown')
    expect(dayTitle(day('2027-01-01', 1, true), '2026-12-31')).toBe('January 2027, day unknown')
    expect(dayTitle(day('2026-11-01', 7, true), '2026-10-25')).toBe('November, day unknown')
  })
})
