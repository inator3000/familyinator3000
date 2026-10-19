import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import PersonEvents from '../../src/components/PersonEvents.vue'

const MYKOLA = '01a1556d-2276-7528-824d-ed9b3df1de3e'
const FAMILY = '01a1556d-0000-7000-8000-00000000000a'
const BIRTH_1921 = '01a1556d-0000-7000-8000-0000000000b1'
const BIRTH_1923 = '01a1556d-0000-7000-8000-0000000000b2'
const MARRIAGE_A = '01a1556d-0000-7000-8000-0000000000c1'
const MARRIAGE_B = '01a1556d-0000-7000-8000-0000000000c2'

const event = (
  id: string,
  type: string,
  year: number,
  preferred: boolean,
  family: { id: string; partner_id: string; partner_name: string } | null = null,
) => ({
  id,
  type,
  custom_type: null,
  label: type === 'birth' ? 'Birth' : 'Marriage',
  date: {
    qualifier: 'exact',
    calendar: 'gregorian',
    start: { year, month: null, day: null },
    end: null,
    phrase: null,
    display: String(year),
    gedcom: String(year),
    earliest: `${year}-01-01`,
    latest: `${year}-12-31`,
    sort_key: year,
  },
  place_text: null,
  description: null,
  note: type === 'birth' && year === 1923 ? 'Military card' : null,
  participants: [],
  created_at: '2026-10-19T00:00:00Z',
  updated_at: '2026-10-19T00:00:00Z',
  role: 'principal',
  preferred,
  family,
  // Every record here is one of two competing ones.
  proof: 'conflicting',
  citations: [],
})

const hanna = { id: FAMILY, partner_id: 'h', partner_name: 'Hanna Shevchuk' }
const person = {
  id: MYKOLA,
  display_name: 'Mykola Kovalenko',
  conflicts: ['birth'],
  events: [
    event(BIRTH_1921, 'birth', 1921, true),
    event(BIRTH_1923, 'birth', 1923, false),
    event(MARRIAGE_A, 'marriage', 1947, true, hanna),
    event(MARRIAGE_B, 'marriage', 1948, false, hanna),
  ],
  relatives: { parents: [], siblings: [], families: [] },
} as unknown as Person

function sent(): Request[] {
  return mocks.fetcher.mock.calls
    .map(
      ([input, init]) => new Request(new URL(String(input), 'https://family.example.test'), init),
    )
    .filter((request) => request.method === 'POST')
}

function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => b.textContent?.trim() === label,
  )
}

describe('Person timeline', () => {
  let wrapper: ReturnType<typeof mount<typeof PersonEvents>> | null = null
  let answer: (response: Response) => void = () => {}
  const refresh = vi.fn(async () => {})

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    refresh.mockClear()
    mocks.fetcher.mockImplementation(() => new Promise<Response>((resolve) => (answer = resolve)))
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    wrapper = mount(PersonEvents, { attachTo: document.body, props: { person, refresh } })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('shows competing birth records together with one way to switch', () => {
    const text = document.body.textContent ?? ''
    expect(text).toContain('Preferred of 2 records')
    expect(text).toContain('1923 · Military card')
    expect(buttons('Make preferred')).toHaveLength(2)
  })

  it('makes a record preferred once, then reloads the person', async () => {
    const [birth] = buttons('Make preferred')
    birth!.click()
    birth!.click()
    await flushPromises()
    expect(refresh).not.toHaveBeenCalled()
    answer(Response.json({}))
    await flushPromises()

    const requests = sent()
    expect(requests).toHaveLength(1)
    expect(new URL(requests[0]!.url).pathname).toBe(`/api/events/${BIRTH_1923}/preferred`)
    expect(await requests[0]!.json()).toEqual({ person_id: MYKOLA })
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('names the family when a family record becomes preferred', async () => {
    buttons('Make preferred')[1]!.click()
    await flushPromises()
    answer(Response.json({}))
    await flushPromises()

    const [request] = sent()
    expect(new URL(request!.url).pathname).toBe(`/api/events/${MARRIAGE_B}/preferred`)
    expect(await request!.json()).toEqual({ family_id: FAMILY })
  })
})
