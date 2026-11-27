// Protects kits audit E2-P2-1: when the server cannot confirm a sign-out, the local session
// is cleared anyway, so the app must leave the private pages: it opens the login page and
// offers to retry the sign-out there instead of staying on the private page, without its
// shell, telling the user to try again.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

const api = vi.hoisted(() => ({
  logoutSession: vi.fn(async () => {
    throw new Error('503 Service Unavailable')
  }),
}))
vi.mock('../../src/api/client', async (original) => {
  const real = await original<typeof import('../../src/api/client')>()
  return { ...real, logoutSession: api.logoutSession }
})

import App from '../../src/App.vue'
import type { User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  vi.unstubAllGlobals()
  wrapper?.unmount()
  wrapper = undefined
  document.body.innerHTML = ''
})

describe('signing out while the server is down', () => {
  it('opens the login page and offers to retry the sign-out', async () => {
    setActivePinia(createPinia())
    // The shell's version footer asks the server too; nothing else is mocked here.
    vi.stubGlobal('fetch', async () => new Response(null, { status: 404 }))
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/', component: { template: '<p>dashboard</p>' } },
        { path: '/login', component: { template: '<p>login</p>' }, meta: { public: true } },
      ],
    })
    await router.push('/')
    useAuthStore().applyUser({
      id: '019f0000-0000-7000-8000-00000000000a',
      username: 'x',
      email: null,
      avatar_url: null,
      locale: 'en',
      is_admin: false,
      workspaces: [],
      default_workspace_id: null,
    } as unknown as User)
    wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
    await flushPromises()

    // Sign out is in the account menu at the sidebar's foot.
    document.body.querySelector<HTMLElement>('[aria-haspopup="menu"][aria-expanded]')?.click()
    await flushPromises()
    const signOut = [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
      (item) => item.textContent?.trim() === 'Sign out',
    )
    if (!signOut) throw new Error('no Sign out in the account menu')
    signOut.click()
    await flushPromises()

    expect(api.logoutSession).toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/login')
    expect(document.body.textContent).toContain('Retry sign-out')
  })
})
