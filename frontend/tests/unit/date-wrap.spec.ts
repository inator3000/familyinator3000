import { describe, expect, it } from 'vitest'
import { unbrokenDate } from '../../src/lib/dates'

// Where a narrow date column may wrap a date text: the pieces between ordinary spaces.
const lines = (text: string) => text.split(' ').map((piece) => piece.replaceAll('\u00a0', ' '))

describe('unbrokenDate', () => {
  it('reads exactly as the server wrote it', () => {
    for (const text of [
      'abt. 24 May 2010',
      'bet. 3 May 1910 and 4 Jun 1912',
      '3 May 1910–4 Jun 1912',
      'abt. 21 Feb 1894 O.S.',
      '(навесні, після війни)',
    ])
      expect(unbrokenDate(text).replaceAll('\u00a0', ' ')).toBe(text)
  })

  it('never breaks a single date, its qualifier included', () => {
    for (const text of [
      'abt. 24 May 2010',
      'calc. 28 May 2010',
      'est. 12 Dec 1888',
      'bef. 30 Nov 1999',
      'aft. 30 Nov 1926',
      'from 28 May 2010',
      'to May 1930',
      '24 May 2010',
    ])
      expect(lines(unbrokenDate(text))).toEqual([text])
  })

  it('breaks a range only between its two dates', () => {
    expect(lines(unbrokenDate('bet. 3 May 1910 and 4 Jun 1912'))).toEqual([
      'bet. 3 May 1910',
      'and 4 Jun 1912',
    ])
    expect(lines(unbrokenDate('bet. 1910 and 1915'))).toEqual(['bet. 1910', 'and 1915'])
    // A from–to range has no space; it breaks after the dash.
    expect(lines(unbrokenDate('3 May 1910–4 Jun 1912'))).toEqual(['3 May 1910–4 Jun 1912'])
  })

  it('lets a Julian mark and a family line break between their dates', () => {
    expect(lines(unbrokenDate('abt. 21 Feb 1894 O.S.'))).toEqual(['abt. 21 Feb 1894', 'O.S.'])
    expect(
      lines(unbrokenDate('m. abt. 28 Sep 1912 · div. bet. 3 May 1950 and 4 Jun 1952')),
    ).toEqual(['m. abt. 28 Sep 1912', '·', 'div. bet. 3 May 1950', 'and 4 Jun 1952'])
    expect(lines(unbrokenDate('b. est. 1921'))).toEqual(['b. est. 1921'])
  })
})
