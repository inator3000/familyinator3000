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

vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

import { setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import SettingsView from '../../src/views/settings/SettingsView.vue'

const misaka: User = {
  id: '019f71aa-0000-7000-8000-000000000001',
  username: 'misaka',
  email: 'misaka@example.test',
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [
    {
      id: '019f71aa-0000-7000-8000-0000000000w1',
      kind: 'personal',
      name: 'Personal',
      role: 'owner',
    },
  ],
  default_workspace_id: '019f71aa-0000-7000-8000-0000000000w1',
} as unknown as User

function buttonText(): string[] {
  return [...document.body.querySelectorAll('button, a')].map(
    (element) => element.textContent?.replace(/\s+/g, ' ').trim() ?? '',
  )
}

async function visitSettings() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/settings', component: SettingsView },
      { path: '/:other(.*)*', component: { template: '<p>elsewhere</p>' } },
    ],
  })
  await router.push('/settings')
  const wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
  return wrapper
}

describe('Settings', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async () => Response.json([]))
    setActivePinia(createPinia())
    useAuthStore().applyUser(misaka)
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('leaves the tree settings to the tree page and the import to People', async () => {
    wrapper = await visitSettings()
    const text = document.body.textContent ?? ''
    expect(text).not.toContain('How the tree opens on every device')
    expect(buttonText()).not.toContain('Import GEDCOM')
  })

  it('offers the export at the bottom, after the invites', async () => {
    wrapper = await visitSettings()
    const text = document.body.textContent ?? ''
    const invites = text.indexOf('Invites')
    const exported = text.lastIndexOf('Export GEDCOM')
    expect(invites).toBeGreaterThan(-1)
    expect(exported).toBeGreaterThan(invites)
    expect(text.indexOf('Export GEDCOM')).toBeGreaterThan(invites)
  })
})
