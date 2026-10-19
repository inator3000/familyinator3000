import { describe, expect, it } from 'vitest'
import { validDraft, validText, validValue } from '../../src/lib/places'
import { range } from '../support/placesUi'

const empty = { from: '', to: '', julian: false }

describe('A name’s or a jurisdiction’s range', () => {
  it.each([
    ['TO 1919', range('to', 1919), { from: '', to: '1919' }, 'until 1919'],
    ['FROM 1923', range('from', 1923), { from: '1923', to: '' }, 'from 1923'],
    ['FROM 1919 TO 1925', range('from_to', 1919, 1925), { from: '1919', to: '1925' }, '1919–1925'],
  ])(
    'reads %s into the inputs and composes it back to the same text',
    (text, stored, inputs, shown) => {
      const draft = validDraft(stored)
      expect(draft).toMatchObject(inputs)
      // Composed from the inputs alone (as a new row would), it is the stored GEDCOM text.
      expect(validValue(null, empty, draft)).toEqual({ text })
      expect(stored.gedcom).toBe(text)
      expect(validText(stored)).toBe(shown)
    },
  )

  it('is always (nothing sent) with both inputs empty', () => {
    expect(validValue(null, empty, { ...empty })).toBeNull()
    expect(validDraft(null)).toEqual(empty)
    expect(validText(null)).toBe('')
  })

  it('keeps a range the inputs cannot say exactly until it is edited', () => {
    const stored = range('about', 1921)
    const loaded = validDraft(stored)
    expect(validValue(stored, loaded, { ...loaded })).toMatchObject({
      qualifier: 'about',
      start: { year: 1921 },
    })
    expect(validValue(stored, loaded, { ...loaded, to: '1925' })).toEqual({
      text: 'FROM 1921 TO 1925',
    })
  })

  it('keeps the Julian calendar of a recorded range when it is edited', () => {
    const stored = { ...range('to', 1919), calendar: 'julian' as const }
    const loaded = validDraft(stored)
    expect(validValue(stored, loaded, { ...loaded, to: '1918' })).toEqual({
      text: 'TO @#DJULIAN@ 1918',
    })
  })
})
