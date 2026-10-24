import { describe, expect, it } from 'vitest'
import type { SuggestionKind } from '../../src/api/contracts'
import {
  gapCounts,
  gapsOf,
  suggestionText,
  suggestionWords,
  treeResearch,
} from '../../src/lib/research'

// The tree's research mode reads each drawn person's suggestion kinds (the server's
// `suggestions`, one rule with the person page and the Dashboard: backend
// tests/test_research_suggestions.py). The legend's chips group them; a card counts them all.
describe('research chips on the tree', () => {
  it('groups the suggestions into the legend’s chips, the parents by how many are missing', () => {
    expect(gapsOf(['parents'], 2)).toEqual(['no-parents'])
    expect(gapsOf(['parents'], 1)).toEqual(['one-parent'])
    expect(
      gapsOf(['conflict', 'source', 'names_source', 'birth', 'death', 'duplicate'], 0),
    ).toEqual(['no-birth', 'no-death', 'unsourced', 'conflict', 'duplicate'])
    expect(gapsOf(['photo', 'sex', 'patronymic', 'surname'], 0)).toEqual(['photo', 'names', 'sex'])
    expect(gapsOf([], 0)).toEqual([])
  })

  it('counts people, not suggestions, for each chip', () => {
    const found = treeResearch({
      people: [
        { id: 'a', suggestions: ['source', 'events_source', 'parents'] },
        { id: 'b', suggestions: ['patronymic', 'surname'] },
        { id: 'c', suggestions: [] },
      ],
      missing_parents: [{ person_id: 'a', family_id: null, missing: 1, direct: true }],
    })
    expect(found.suggestions.get('a')).toHaveLength(3)
    const counts = gapCounts(found.gaps)
    expect([counts.unsourced, counts['one-parent'], counts.names, counts.sex]).toEqual([1, 1, 1, 0])
  })
})

describe('a card’s suggestions in short words', () => {
  const kinds: SuggestionKind[] = [
    'conflict',
    'source',
    'source',
    'names_source',
    'birth',
    'parents',
  ]

  it('lists them in order, alike ones once with how many', () => {
    expect(suggestionWords(kinds)).toEqual([
      'choose the preferred record',
      'find sources (3)',
      'add birth',
      'add parents',
    ])
    expect(suggestionWords(['parents'], 1)).toEqual(['add a parent'])
  })

  it('says how many for the card’s label', () => {
    expect(suggestionText(kinds)).toBe(
      '6 research suggestions: choose the preferred record, find sources (3), add birth, add parents',
    )
    expect(suggestionText(['photo'])).toBe('1 research suggestion: add a photo')
    expect(suggestionText([])).toBe('')
  })
})
