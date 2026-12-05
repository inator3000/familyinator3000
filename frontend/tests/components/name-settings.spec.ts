import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Settings → Archive → Names (after familyinator#276): the card has one switch, «Patronymics»,
// so it says that switch's state («Patronymics on» / «Patronymics off») instead of a count
// («1 of 1 options on»). The real API client and store run; only the network is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse, type User } from '../../src/api/client'
import NameSettingsCard from '../../src/components/NameSettingsCard.vue'
import { useAuthStore } from '../../src/stores/auth'

const WORKSPACE = '019f71aa-0000-7000-8000-0000000000w1'
const owner = {
  id: '019f71aa-0000-7000-8000-000000000001',
  username: 'misaka',
  email: null,
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role: 'owner' }],
  default_workspace_id: WORKSPACE,
} as unknown as User

// The archive's switch as the server keeps it.
let settings = { patronymics: true }

async function reply(input: unknown, init?: RequestInit): Promise<Response> {
  const request = new Request(
    new URL(String(input instanceof Request ? input.url : input), 'https://x.test'),
    init,
  )
  if (new URL(request.url).pathname !== '/api/name-settings')
    return Response.json({ detail: 'not here' }, { status: 404 })
  if (request.method === 'PATCH') settings = { ...settings, ...(await request.json()) }
  return Response.json(settings)
}

const card = () => document.body.querySelector('.fam-switches__open')?.textContent ?? ''

describe('Settings → Names', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    settings = { patronymics: true }
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(reply)
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    useAuthStore().applyUser(owner)
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function mountCard() {
    wrapper = mount(NameSettingsCard, { attachTo: document.body })
    await flushPromises()
  }

  it('says the one switch’s state, and follows it when it is switched', async () => {
    await mountCard()
    expect(card()).toContain('Patronymics on')
    expect(card()).not.toMatch(/of 1/)

    const open = [...document.body.querySelectorAll<HTMLElement>('button')].find((item) =>
      item.textContent?.includes('Edit name options'),
    )!
    open.click()
    await flushPromises()
    document.body.querySelector<HTMLElement>('dialog[open] [role="switch"]')!.click()
    await flushPromises()

    expect(settings.patronymics).toBe(false)
    expect(card()).toContain('Patronymics off')
    expect(card()).not.toContain('Patronymics on')
  })

  it('says «Patronymics off» for an archive that has them off', async () => {
    settings = { patronymics: false }
    await mountCard()
    expect(card()).toContain('Patronymics off')
  })
})
