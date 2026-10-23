import { describe, expect, it } from 'vitest'
import { nodeYears } from '../../src/lib/people'

// The server's lifespans (domain/people.py lifespan, dates.short) as tree cards print them.
describe('the years on a tree card', () => {
  it('shortens calculated, about and estimated years to "c."', () => {
    expect(nodeYears('b. calc. 1966')).toBe('b. c.1966')
    expect(nodeYears('abt. 1890–1933')).toBe('c.1890–1933')
    expect(nodeYears('est. 1860–calc. 1920')).toBe('c.1860–c.1920')
  })

  it('writes before and after as "<" and ">"', () => {
    expect(nodeYears('abt. 1938–bef. 2008')).toBe('c.1938–<2008')
    expect(nodeYears('calc. 1941–aft. 2015')).toBe('c.1941–>2015')
    expect(nodeYears('b. aft. 1993')).toBe('b. >1993')
  })

  it('keeps the last two digits of a range within one century, the whole year across one', () => {
    expect(nodeYears('1886/1888–1952/1954')).toBe('1886/88–1952/54')
    expect(nodeYears('1799/1801–1850')).toBe('1799/1801–1850')
  })

  it('leaves plain years, open ends and no dates as they are', () => {
    expect(nodeYears('1921–1998')).toBe('1921–1998')
    expect(nodeYears('b. 1952')).toBe('b. 1952')
    expect(nodeYears('abt. 1865–?')).toBe('c.1865–?')
    expect(nodeYears('no dates')).toBe('no dates')
  })
})
