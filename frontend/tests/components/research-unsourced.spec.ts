import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import PersonRow from '../../src/components/PersonRow.vue'
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import PeopleView from '../../src/views/people/PeopleView.vue'
import { summary } from '../support/proofFixtures'

const urlOf = (input: unknown) =>
  new URL(String(input instanceof Request ? input.url : input), 'https://family.example.test')
const peopleRequests = () =>
  mocks.fetcher.mock.calls
    .map(([input]) => urlOf(input))
    .filter((url) => url.pathname === '/api/people')

const dashboard = {
  today: '2026-10-21',
  totals: {
    people: 14,
    families: 6,
    events: 40,
    living: 4,
    generations: 5,
    sources: 8,
    first_birth_year: 1860,
    last_birth_year: 1985,
  },
  research: {
    missing_parents: 3,
    with_conflicts: 1,
    without_birth_date: 2,
    without_parents: 2,
    without_sources: 4,
    unsourced_events: 9,
    unsourced_names: 3,
    unsourced_facts: 12,
    unsourced_people: 5,
  },
  home: null,
  coverage: [],
  on_this_day: [],
  recent: [],
}

function routerAt() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: DashboardView },
      { path: '/people', component: PeopleView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
}

let wrapper: ReturnType<typeof mount> | null = null
beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    const url = urlOf(input)
    if (url.pathname === '/api/dashboard') return Response.json(dashboard)
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountAt(path: string) {
  const router = routerAt()
  await router.push(path)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
  return router
}

describe('facts without a source', () => {
  it('the dashboard counts them and opens the filtered People list', async () => {
    const router = await mountAt('/')
    const row = [...document.body.querySelectorAll('.inator-interactive-row')].find((element) =>
      element.textContent?.includes('without a source'),
    )!
    expect(row.textContent?.replace(/\s+/g, ' ').trim()).toBe(
      '12 facts without a source · in 5 people',
    )
    row.querySelector<HTMLButtonElement>('.inator-interactive-row__main')!.click()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/people?unsourced=true')
    expect(peopleRequests().at(-1)?.searchParams.get('unsourced')).toBe('true')
  })

  it('Home words one fact in one person in the singular', async () => {
    const research = dashboard.research
    dashboard.research = { ...research, unsourced_facts: 1, unsourced_people: 1 }
    try {
      await mountAt('/')
      expect(document.body.textContent).toContain('1 fact without a source · in 1 person')
    } finally {
      dashboard.research = research
    }
  })

  it('Home totals count the sources', async () => {
    await mountAt('/')
    const card = [...document.body.querySelectorAll('.inator-metric-card')].find(
      (element) =>
        element.querySelector('.inator-metric-card__label')?.textContent?.trim() === 'Sources',
    )
    expect(card?.textContent?.replace('Sources', '').trim()).toBe('8')
  })

  it('People keeps the filter in the address and drops it with the address', async () => {
    const router = await mountAt('/people?unsourced=true')
    expect(peopleRequests().at(-1)?.searchParams.get('unsourced')).toBe('true')
    await router.push('/people')
    await flushPromises()
    expect(peopleRequests().at(-1)?.searchParams.has('unsourced')).toBe(false)
  })

  it('People writes the filter back with the next search', async () => {
    const router = await mountAt('/people?unsourced=true')
    const input = document.body.querySelector<HTMLInputElement>('input')!
    input.value = 'Kov'
    input.dispatchEvent(new Event('input'))
    await new Promise((resolve) => setTimeout(resolve, 300))
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ q: 'Kov', unsourced: 'true' })
    const last = peopleRequests().at(-1)?.searchParams
    expect([last?.get('q'), last?.get('unsourced')]).toEqual(['Kov', 'true'])
  })

  it('a person row shows the hollow ring only for someone with no source', async () => {
    const router = routerAt()
    wrapper = mount(PersonRow, {
      props: { person: summary({ sourced: false }) },
      global: { plugins: [router] },
    })
    expect(wrapper.find('.fam-mark--unconfirmed[aria-label="No source"]').exists()).toBe(true)
    await wrapper.setProps({ person: summary({ sourced: true }) })
    expect(wrapper.find('.fam-mark--unconfirmed').exists()).toBe(false)
  })
})
