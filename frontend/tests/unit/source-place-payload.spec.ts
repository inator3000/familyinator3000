import { describe, expect, it } from 'vitest'
import { placeRefOf } from '../../src/lib/places'
import {
  emptySourceDraft,
  type SourceDraft,
  sourceCreatePayload,
  sourcePatchPayload,
} from '../../src/lib/sources'
import { LUBNY, sorochyntsiAt } from '../support/placePickerFixtures'

const saved: SourceDraft = {
  ...emptySourceDraft(),
  title: 'Metric book, 1921',
  place: placeRefOf(sorochyntsiAt()),
  place_text: 's. Sorochintsy',
}

describe('a source’s place in its payloads', () => {
  it('sends the picked place and the wording apart', () => {
    expect(sourceCreatePayload(saved)).toMatchObject({
      place_id: sorochyntsiAt().id,
      place_text: 's. Sorochintsy',
    })
  })

  it('sends place_id only when it changed: the new id, or null to clear it', () => {
    expect(sourcePatchPayload(saved, { ...saved, place_text: 'Sorochintsy' })).toEqual({
      place_text: 'Sorochintsy',
    })
    expect(sourcePatchPayload(saved, { ...saved, place: { ...LUBNY } })).toEqual({
      place_id: LUBNY.id,
    })
    expect(sourcePatchPayload(saved, { ...saved, place: null })).toEqual({ place_id: null })
  })
})
