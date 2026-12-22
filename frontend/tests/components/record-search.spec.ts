// «Nobody by that name yet» stood under the box from the first letter on, before any answer,
// and stayed when the search failed: on a slow connection that sends people off to add someone
// who is in the archive already.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import CiteSourcePicker from '../../src/components/CiteSourcePicker.vue'
import FocusPicker from '../../src/components/FocusPicker.vue'
import MediaLinkDrawer from '../../src/components/MediaLinkDrawer.vue'
import PersonMergeDialog from '../../src/components/PersonMergeDialog.vue'
import PersonSearch from '../../src/components/PersonSearch.vue'
import PlacePicker from '../../src/components/PlacePicker.vue'
import PlaceSearchPick from '../../src/components/PlaceSearchPick.vue'
import { useComboSearch } from '../../src/lib/comboSearch'
import TimelineView from '../../src/views/timeline/TimelineView.vue'
import { personRecord, summary } from '../support/proofFixtures'
import { signInAs } from '../support/signIn'

type Reply = (q: string | null) => Response | Promise<Response>
const LISTS = ['/api/people', '/api/places', '/api/sources']
const page = (items: unknown[]) =>
  Response.json({ items, total: items.length, has_more: false, next_cursor: null })
let reply: Reply
let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  document.body.innerHTML = ''
  setActivePinia(createPinia())
  signInAs('owner')
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    const url = new URL(String(input instanceof Request ? input.url : input), 'https://family.test')
    if (!LISTS.includes(url.pathname)) return Response.json({ items: [], person: null })
    return reply(url.searchParams.get('q'))
  })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function show(component: object, props: Record<string, unknown>) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:p(.*)*', component: { template: '<p />' } }],
  })
  wrapper = mount(component, { props, attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
}
const text = () => document.body.textContent!.replace(/\s+/g, ' ')
async function type(label: string, value: string) {
  const box = document.body.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)
  if (!box) throw new Error(`no box called ${label}`)
  box.value = value
  box.dispatchEvent(new Event('input'))
  await flushPromises()
}
const NOBODY =
  /Nobody by that name|No place by that name|No place matches|No source matches|Nothing found\./

const BOXES: [string, () => Promise<void>, string][] = [
  [
    'Add person, someone who is in the archive',
    async () => {
      await show(AddPersonDrawer, {
        show: false,
        target: { anchor: { id: 'p-anchor', name: 'Ivan' }, relation: 'child' },
      })
      await wrapper!.setProps({ show: true })
      await flushPromises()
      ;[...document.body.querySelectorAll<HTMLElement>('button, [role="radio"], label')]
        .find((one) => /existing|in the archive/i.test(one.textContent ?? ''))!
        .click()
      await flushPromises()
    },
    'Search people',
  ],
  [
    'the merge of a person',
    () => show(PersonMergeDialog, { show: true, person: personRecord() }),
    'Search the person to merge into',
  ],
  ['a place of an event', () => show(PlacePicker, { modelValue: null }), 'Search place'],
  ['the place to merge into', () => show(PlaceSearchPick, { label: 'Place' }), 'Search places'],
  ['a source to cite', () => show(CiteSourcePicker, {}), 'Search sources'],
  [
    'a person to link a photo to',
    async () => {
      await show(MediaLinkDrawer, { show: false, media: null })
      await wrapper!.setProps({ show: true })
      await flushPromises()
    },
    'Search people',
  ],
  [
    'a person on the tree',
    async () => {
      await show(FocusPicker, { focus: null })
      document.body.querySelector<HTMLButtonElement>('.fam-picker')!.click()
      await flushPromises()
    },
    'Find on tree',
  ],
  ['whose timeline to show', () => show(TimelineView, {}), 'Search people for the timeline'],
]

describe.each(BOXES)('the search for %s', (_name, open, label) => {
  it('says nobody is found only once the server has said so', async () => {
    let answer = (_: Response) => {}
    reply = (q) =>
      q === null
        ? page([])
        : new Promise((resolve) => {
            answer = resolve
          })
    await open()
    await type(label, 'Orysia')
    expect(text()).not.toMatch(NOBODY)
    expect(text()).toContain('Searching…')

    await vi.waitFor(() =>
      expect(mocks.fetcher.mock.calls.some(([input]) => String(input).includes('q=Orysia'))).toBe(
        true,
      ),
    )
    expect(text()).not.toMatch(NOBODY)
    answer(page([]))
    await vi.waitFor(() => expect(text()).toMatch(NOBODY))
  })

  it('says that it failed, and asks again with «Try again»', async () => {
    let down = true
    reply = (q) =>
      down && q !== null ? Response.json({ detail: 'down' }, { status: 503 }) : page([])
    await open()
    await type(label, 'Orysia')
    await vi.waitFor(() => expect(text()).toContain('Try again'))
    expect(text()).not.toMatch(NOBODY)

    down = false
    ;[...document.body.querySelectorAll('button')]
      .find((button) => button.textContent?.trim() === 'Try again')!
      .click()
    await vi.waitFor(() => expect(text()).toMatch(NOBODY))
  })
})

describe('the search for a person', () => {
  const orysia = summary({ id: 'p-orysia', display_name: 'Orysia Kovalenko' })

  it('shows nothing from a search whose box was emptied before it answered', async () => {
    let answer = (_: Response) => {}
    reply = () => new Promise((resolve) => (answer = resolve))
    await show(PersonSearch, { label: 'Search people', query: '' })
    await wrapper!.setProps({ 'onUpdate:query': (query: string) => wrapper!.setProps({ query }) })
    await type('Search people', 'Orysia')
    await vi.waitFor(() => expect(mocks.fetcher).toHaveBeenCalled())
    await type('Search people', '')
    answer(page([orysia]))
    await flushPromises()
    expect(text()).not.toContain('Orysia Kovalenko')
  })

  it('does not call someone unknown who is on the form already', async () => {
    reply = () => page([orysia])
    await show(PersonSearch, { label: 'Search people', query: 'Orysia', exclude: ['p-orysia'] })
    await vi.waitFor(() => expect(text()).toContain('Everyone by that name is here already.'))
    expect(text()).not.toMatch(NOBODY)
  })
})

describe('what a photo is linked to', () => {
  it('is searched again among sources when the kind changes, and no person stays listed', async () => {
    const lists: string[] = []
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const url = new URL(
        String(input instanceof Request ? input.url : input),
        'https://family.test',
      )
      lists.push(`${url.pathname}?q=${url.searchParams.get('q') ?? ''}`)
      if (url.pathname === '/api/people')
        return page([summary({ id: 'p-orysia', display_name: 'Orysia Kovalenko' })])
      return url.pathname === '/api/sources'
        ? page([{ id: 's1', label: 'S1', title: 'Orysia’s letter', date: null }])
        : Response.json({ items: [] })
    })
    await show(MediaLinkDrawer, { show: false, media: null })
    await wrapper!.setProps({ show: true })
    await type('Search people', 'Orysia')
    await vi.waitFor(() => expect(lists).toContain('/api/people?q=Orysia'))
    await flushPromises()
    expect(text()).toContain('Orysia Kovalenko')

    ;[...document.body.querySelectorAll<HTMLElement>('[role="radio"]')]
      .find((one) => one.textContent?.trim() === 'Source')!
      .click()
    await flushPromises()
    expect(text()).not.toContain('Orysia Kovalenko')
    await vi.waitFor(() => expect(text()).toContain('Orysia’s letter'))
    expect(lists).toContain('/api/sources?q=Orysia')
  })
})

describe('a filter that searches as it is typed into', () => {
  it('keeps the answer to the last text, not the one that came last', async () => {
    const answers = new Map<string | undefined, (names: string[]) => void>()
    const scope = effectScope()
    const field = scope.run(() =>
      useComboSearch<string>({
        search: (q) => new Promise((resolve) => answers.set(q, resolve)),
        option: (name) => ({ value: name, label: name }),
        chosen: ref(null),
      }),
    )!
    field.query.value = 'Ol'
    await vi.waitFor(() => expect(answers.has('Ol')).toBe(true))
    field.query.value = 'Olha'
    await vi.waitFor(() => expect(answers.has('Olha')).toBe(true))
    answers.get('Olha')!(['Olha'])
    await flushPromises()
    answers.get('Ol')!(['Oleh', 'Olha'])
    await flushPromises()

    expect(field.options.value.map((one) => one.label)).toEqual(['Olha'])
    scope.stop()
  })
})
