import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Misaka 19511: «у нас вкладка називається people, а в рядку person мб якось однаково назвати?»
// The person page lives at /people/<id>, as the places, sources and events do under their
// list's name; the first address, /person/<id>, keeps leading there.

const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import App from '../../src/App.vue'
import { setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'

const ID = '01a16ee3-ba9f-750b-8e81-ced4f4d95973'

beforeEach(() => {
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async () =>
    Response.json({ detail: 'not here' }, { status: 404 }),
  )
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'tester',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [],
    default_workspace_id: null,
  } as unknown as User)
})

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('the person page’s address', () => {
  it('is /people/<id>, the person page', async () => {
    const { router } = await import('../../src/router')
    await router.push(`/people/${ID}`)
    expect(router.currentRoute.value.path).toBe(`/people/${ID}`)
    expect(router.currentRoute.value.meta.title).toBe('Person')
  })

  it('takes an old /person/<id> link there, with its query and hash', async () => {
    const { router } = await import('../../src/router')
    await router.push(`/person/${ID}?suggest=birth#person-events`)
    expect(router.currentRoute.value.fullPath).toBe(`/people/${ID}?suggest=birth#person-events`)
    expect(router.currentRoute.value.meta.title).toBe('Person')
  })

  it('keeps People current in the main menu, also when an old link led there', async () => {
    const { router } = await import('../../src/router')
    for (const address of [`/people/${ID}`, `/person/${ID}`]) {
      await router.push('/')
      await router.push(address)
      wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
      await flushPromises()
      const current = [...document.body.querySelectorAll('.n-menu-item-content--selected')].map(
        (item) => item.textContent?.trim(),
      )
      expect(current, address).toContain('People')
      wrapper.unmount()
      wrapper = null
    }
  })
})
