// A list page writes its search into the address a moment after the typing stops. Left within that
// moment, it wrote the search into the next page's address.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
vi.hoisted(() => {
  globalThis.fetch = async () =>
    Response.json({ items: [], total: 0, has_more: false, next_cursor: null, person: null })
})

import { setTokensFromResponse } from '../../src/api/client'
import PeopleView from '../../src/views/people/PeopleView.vue'
import PhotosView from '../../src/views/photos/PhotosView.vue'
import PlacesView from '../../src/views/places/PlacesView.vue'
import SourcesView from '../../src/views/sources/SourcesView.vue'
import { signInAs } from '../support/signIn'

let wrapper: ReturnType<typeof mount> | null = null
beforeEach(() => {
  document.body.innerHTML = ''
  setActivePinia(createPinia())
  signInAs('owner')
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('a list left in the middle of a search', () => {
  it.each([
    ['Search people', PeopleView],
    ['Search places', PlacesView],
    ['Search sources', SourcesView],
    ['Search photos', PhotosView],
  ])('leaves the next page’s address alone: %s', async (label, view) => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/list', component: view },
        { path: '/tree', component: { template: '<p>tree</p>' } },
      ],
    })
    await router.push('/list')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    const box = document.body.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)!
    box.value = 'Ivan'
    box.dispatchEvent(new Event('input'))
    await router.push('/tree')
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(router.currentRoute.value.fullPath).toBe('/tree')
  })
})
