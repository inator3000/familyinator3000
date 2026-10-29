import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import ResearchSuggestions from '../../src/components/ResearchSuggestions.vue'
import type { Suggestion } from '../../src/lib/suggestions'

const EVENT = '01a1566f-0000-7000-8000-0000000000e1'

const suggestions: Suggestion[] = [
  {
    key: 'source',
    kind: 'source',
    title: 'Find a source for the birth',
    text: 'No record proves it yet.',
    button: 'Add source',
    action: { kind: 'source', eventId: EVENT },
  },
  {
    key: 'sex',
    kind: 'sex',
    title: 'Set the sex',
    text: 'The relation names need it.',
    button: 'Female',
    action: { kind: 'edit' },
    second: { button: 'Male', action: { kind: 'edit' } },
    dismiss: 'Not needed',
  },
]

/** What Tab reaches, in order: a button, a link, or anything else made focusable. */
function tabStops(root: Element): Element[] {
  return [...root.querySelectorAll('button, a[href], input, select, textarea, [tabindex]')].filter(
    (el) => !el.hasAttribute('disabled') && el.getAttribute('tabindex') !== '-1',
  )
}

// Audit 2 C-P2-1: every suggestion row was a focusable button that did nothing, with the real
// buttons inside it.
describe('research suggestions by keyboard', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('stops Tab only on the actions, none inside another control', () => {
    wrapper = mount(ResearchSuggestions, { props: { suggestions }, attachTo: document.body })
    const stops = tabStops(wrapper.element)
    expect(stops.map((el) => el.textContent?.trim())).toEqual([
      'Add source',
      'Female',
      'Male',
      'Not needed',
    ])
    for (const stop of stops)
      expect(stop.parentElement?.closest('button, a[href], [role="button"]')).toBeNull()
  })

  it('still answers each action', async () => {
    wrapper = mount(ResearchSuggestions, { props: { suggestions }, attachTo: document.body })
    const button = (label: string) =>
      tabStops(wrapper!.element).find((el) => el.textContent?.trim() === label) as HTMLElement
    button('Add source').click()
    button('Male').click()
    button('Not needed').click()
    expect(wrapper.emitted('follow')?.map(([s]) => (s as Suggestion).action)).toEqual([
      { kind: 'source', eventId: EVENT },
      { kind: 'edit' },
    ])
    expect(wrapper.emitted('dismiss')?.map(([s]) => (s as Suggestion).key)).toEqual(['sex'])
  })
})
