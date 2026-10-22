import { describe, expect, it } from 'vitest'
import { dateRuns } from '../../src/lib/dates'

// Where a narrow date column may wrap a date text: at the spaces outside its dates.
function lines(text: string): string[] {
  const parts = ['']
  for (const run of dateRuns(text)) {
    if (run.date) parts[parts.length - 1] += run.text
    else {
      const [first, ...rest] = run.text.split(' ')
      parts[parts.length - 1] += first
      parts.push(...rest)
    }
  }
  return parts.filter(Boolean)
}

describe('dateRuns', () => {
  it('joins back to the text the server wrote', () => {
    for (const text of [
      'abt. 24 May 2010',
      'bet. 3 May 1910 and 4 Jun 1912',
      '3 May 1910–4 Jun 1912',
      'abt. 21 Feb 1894 O.S.',
      '(навесні, після війни)',
    ])
      expect(
        dateRuns(text)
          .map((run) => run.text)
          .join(''),
      ).toBe(text)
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
      expect(lines(text)).toEqual([text])
  })

  it('breaks a range only between its two dates', () => {
    expect(lines('bet. 3 May 1910 and 4 Jun 1912')).toEqual(['bet. 3 May 1910', 'and 4 Jun 1912'])
    expect(lines('bet. 1910 and 1915')).toEqual(['bet. 1910', 'and 1915'])
  })

  it('lets a Julian mark and a family line break between their dates', () => {
    expect(lines('abt. 21 Feb 1894 O.S.')).toEqual(['abt. 21 Feb 1894', 'O.S.'])
    expect(lines('m. abt. 28 Sep 1912 · div. bet. 3 May 1950 and 4 Jun 1952')).toEqual([
      'm. abt. 28 Sep 1912',
      '·',
      'div. bet. 3 May 1950',
      'and 4 Jun 1952',
    ])
    expect(lines('b. est. 1921')).toEqual(['b. est. 1921'])
  })

  it('passes a phrase through as plain text', () => {
    expect(dateRuns('(навесні, після війни)')).toEqual([
      { text: '(навесні, після війни)', date: false },
    ])
  })
})
