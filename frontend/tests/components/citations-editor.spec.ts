import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type PropType, ref } from 'vue'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { Select as FormSelect } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import type { Citation } from '../../src/api/contracts'
import CitationFields from '../../src/components/CitationFields.vue'
import CitationsEditor from '../../src/components/CitationsEditor.vue'
import {
  type CitationDraft,
  type CitationProblems,
  citationDrafts,
  citationItems,
  citationsChanged,
} from '../../src/lib/citations'
import {
  buttonNamed,
  citationOut,
  control,
  S1,
  S1_ID,
  S4,
  S4_ID,
  settle,
  sourcePage,
  summaryOf,
  typeInto,
} from '../support/citations'

const C1 = '01a1556d-0000-7000-8000-0000000c0001'
const C2 = '01a1556d-0000-7000-8000-0000000c0002'
const recorded: Citation[] = [
  citationOut(C1, S1, { page: 'ark. 45', quality: 'primary', excerpt: 'Born 14 May' }),
  citationOut(C2, S4, { quality: 'questionable' }),
]

const Host = defineComponent({
  props: {
    initial: { type: Array as PropType<Citation[]>, default: () => [] },
    problems: { type: Object as PropType<CitationProblems>, default: () => ({}) },
  },
  setup(props) {
    const drafts = ref<CitationDraft[]>(citationDrafts(props.initial))
    return () =>
      h(CitationsEditor, {
        modelValue: drafts.value,
        'onUpdate:modelValue': (next: CitationDraft[]) => (drafts.value = next),
        problems: props.problems,
      })
  },
})

describe('Citations editor', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const url = new URL(String(input), 'https://family.example.test')
      if (url.pathname !== '/api/sources') return Response.json({})
      return sourcePage(url.searchParams.get('q') ? [summaryOf(S4)] : [summaryOf(S1)])
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function mountEditor(initial: Citation[] = [], problems: CitationProblems = {}) {
    wrapper = mount(Host, { attachTo: document.body, props: { initial, problems } })
    await flushPromises()
  }
  const drafts = () =>
    wrapper!.findComponent(CitationsEditor).props('modelValue') as CitationDraft[]
  const results = () => [
    ...document.body.querySelectorAll<HTMLButtonElement>('.fam-cite-pick__results button'),
  ]
  function quality(index: number, value: string) {
    wrapper!
      .findAllComponents(CitationFields)
      [index]!.findComponent(FormSelect)
      .vm.$emit('update:modelValue', value)
  }

  it('cites an existing source found by search, with its page and quality', async () => {
    await mountEditor()
    buttonNamed('Cite a source').click()
    await flushPromises()
    expect(document.body.textContent).toContain('Cited lately')
    expect(results()[0]!.textContent).toContain('S1')
    expect(results()[0]!.textContent).toContain('f. 1011, op. 1, spr. 2133 · DAPO')

    await typeInto('Search sources', 'letter')
    await settle()
    const asked = mocks.fetcher.mock.calls.map(
      ([input]) => new URL(String(input), 'https://x.test'),
    )
    expect(asked.at(-1)!.searchParams.get('q')).toBe('letter')
    results()[0]!.click()
    await flushPromises()
    await typeInto('Page', 'p. 2')
    quality(0, 'secondary')
    await flushPromises()

    expect(citationItems(drafts())).toEqual([
      { source_id: S4_ID, page: 'p. 2', quality: 'secondary', excerpt: null, note: null },
    ])
    expect(document.body.textContent).toContain('p. 2 · Secondary')
  })

  it('makes a new source inline, sent as the citation’s source', async () => {
    await mountEditor()
    buttonNamed('Cite a source').click()
    await flushPromises()
    buttonNamed('New source').click()
    await flushPromises()
    await typeInto('Source title', 'Interview with Olha, 1998')
    await typeInto('Text of the record', 'Born in Lubny')

    const [item, ...more] = citationItems(drafts())
    expect(more).toEqual([])
    expect(item).not.toHaveProperty('source_id')
    expect(item).toMatchObject({
      source: { title: 'Interview with Olha, 1998', kind: 'other', repository_id: null },
      excerpt: 'Born in Lubny',
    })
  })

  it('keeps the order and the ids of the citations it keeps', async () => {
    await mountEditor(recorded)
    expect(citationsChanged(recorded, drafts())).toBe(false)

    buttonNamed(`Edit the citation of S4 ${S4.title}`).click()
    await flushPromises()
    await typeInto('Page', 'p. 2')
    quality(0, 'not_assessed')
    buttonNamed(`Remove the citation of S1 ${S1.title}`).click()
    await flushPromises()
    buttonNamed('Cite a source').click()
    await flushPromises()
    results()[0]!.click()
    await flushPromises()

    expect(citationItems(drafts())).toEqual([
      { id: C2, source_id: S4_ID, page: 'p. 2', quality: null, excerpt: null, note: null },
      { source_id: S1_ID, page: null, quality: null, excerpt: null, note: null },
    ])
    expect(citationsChanged(recorded, drafts())).toBe(true)
  })

  it('shows a problem on its row, and opens the row whose field it names', async () => {
    await mountEditor(recorded)
    const [first, second] = drafts()
    await wrapper!.setProps({
      problems: {
        [first!.key]: { page: 'Too long' },
        [second!.key]: { '': 'This source is no longer in the archive.' },
      },
    })
    await flushPromises()

    const rows = [...document.body.querySelectorAll('.fam-cites__list > li')]
    expect(rows[0]!.textContent).toContain('Too long')
    expect(control('Page', rows[0]!).value).toBe('ark. 45')
    expect(rows[1]!.textContent).toContain('This source is no longer in the archive.')
    expect(rows[1]!.querySelector('input[aria-label="Page"]')).toBeNull()
  })

  it('shows the latest search, not an earlier answer that lands after it', async () => {
    let early: (response: Response) => void = () => {}
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const q = new URL(String(input), 'https://x.test').searchParams.get('q')
      if (q === 'let') return new Promise<Response>((resolve) => (early = resolve))
      return sourcePage(q ? [summaryOf(S4)] : [])
    })
    await mountEditor()
    buttonNamed('Cite a source').click()
    await flushPromises()
    await typeInto('Search sources', 'let')
    await settle()
    await typeInto('Search sources', 'letter')
    await settle()
    early(sourcePage([summaryOf(S1)]))
    await flushPromises()

    expect(results().map((row) => row.textContent)).toEqual([expect.stringContaining('S4')])
  })
})
