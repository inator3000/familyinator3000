import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import TreeGenerationLabels from '../../src/components/TreeGenerationLabels.vue'

// A phone's vertical generation labels: a label too long for its row takes a second line after
// a hyphen only when the rest fits on it, so no part of it is ever cut off unmarked (Rei r1
// on #54). happy-dom measures no text: every character is given 5 px.
beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(
    () =>
      ({
        font: '',
        measureText: (text: string) => ({ width: text.length * 5 }),
      }) as never,
  )
})
afterEach(() => vi.restoreAllMocks())

/** One label centred in a tall free band, with `room` px to its neighbours. */
function labelWith(text: string, room: number, compact = true) {
  const wrapper = mount(TreeGenerationLabels, {
    props: { labels: [{ generation: 4, text, y: 500, room }], compact, top: 0, bottom: 1000 },
  })
  return wrapper.find('[role="listitem"]')
}
const twoLines = (text: string, room: number, compact = true) =>
  labelWith(text, room, compact).classes('fam-gens__label--two-lines')

describe('phone generation labels', () => {
  it('keep one line when the whole name fits along the row', () => {
    // 150 px along the edge, 134 for the text: "Great-great-grandchildren" is 125.
    expect(twoLines('Great-great-grandchildren', 200)).toBe(false)
  })

  it('take a second line after the hyphen when both lines fit', () => {
    // 92 px, 76 for the text: "Great-great-" (60) and "grandchildren" (65).
    expect(twoLines('Great-great-grandchildren', 100)).toBe(true)
    // After the space as well: "3rd great-" (50) and "grandchildren" (65).
    expect(twoLines('3rd great-grandchildren', 100)).toBe(true)
  })

  it('keep one line that ends in "…" when the rest would not fit on a second', () => {
    // 62 px, 46 for the text: only "Great-" fits first, "great-grandchildren" (95) not after.
    expect(twoLines('Great-great-grandchildren', 70)).toBe(false)
    expect(twoLines('3rd great-grandchildren', 70)).toBe(false)
    // The glass's 1 px border counts too: 80 px, 64 for the text, so "grandchildren" (65)
    // would not fit on the second line.
    expect(twoLines('Great-great-grandchildren', 88)).toBe(false)
    // One word has nowhere to break.
    expect(twoLines('Grandchildren', 70)).toBe(false)
  })

  it('leave the desktop labels to wrap by themselves', () => {
    expect(twoLines('Great-great-grandchildren', 100, false)).toBe(false)
  })
})
