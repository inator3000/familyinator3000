import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import { useTreeSettingsStore } from '../../src/stores/treeSettings'

const FIRST = '019f0000-0000-7000-8000-00000000000a'
const SECOND = '019f0000-0000-7000-8000-00000000000b'
const member = (id: string) =>
  ({
    id,
    username: id,
    default_workspace_id: FIRST,
    workspaces: [
      { id: FIRST, name: 'First', role: 'owner' },
      { id: SECOND, name: 'Second', role: 'owner' },
    ],
  }) as unknown as User

describe('two tree settings changed at once', () => {
  const sent: { body: unknown; archive: string | null }[] = []
  let release: () => void = () => {}

  beforeEach(() => {
    sent.length = 0
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    useAuthStore().applyUser(member('jordan'))
    useAuthStore().setActiveWorkspace(FIRST)
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const request =
        input instanceof Request ? input : new Request(`https://family.test${input}`, init)
      sent.push({ body: await request.json(), archive: request.headers.get('x-workspace-id') })
      // The first save is slow; the second waits for it.
      if (sent.length === 1) await new Promise<void>((resolve) => (release = resolve))
      return Response.json({})
    })
  })

  it('are both saved in the archive they were made in, though another one is open by then', async () => {
    const settings = useTreeSettingsStore()
    void settings.update({ minimap: false })
    void settings.update({ mode: 'blood' })
    await flushPromises()
    useAuthStore().setActiveWorkspace(SECOND)
    release()
    await flushPromises()

    expect(sent).toEqual([
      { body: { minimap: false }, archive: FIRST },
      { body: { mode: 'blood' }, archive: FIRST },
    ])
  })

  it('are not saved for someone else who has signed in meanwhile', async () => {
    const settings = useTreeSettingsStore()
    void settings.update({ minimap: false })
    const second = settings.update({ mode: 'blood' })
    await flushPromises()
    useAuthStore().applyUser(member('robin'))
    release()

    expect(await second).toBe(false)
    expect(sent).toHaveLength(1)
  })
})

it('a change made while the settings are still loading is not undone by their late answer', async () => {
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  useAuthStore().applyUser(member('jordan'))
  let answer: (settings: Response) => void = () => {}
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation((input: unknown, init?: RequestInit) => {
    const method = input instanceof Request ? input.method : (init?.method ?? 'GET')
    return method === 'GET'
      ? new Promise<Response>((resolve) => (answer = resolve))
      : new Promise<Response>(() => {})
  })
  const settings = useTreeSettingsStore()
  const loaded = settings.ensure()
  await flushPromises()
  void settings.update({ mode: 'blood' })
  answer(Response.json({ mode: 'direct', minimap: false }))
  await loaded
  expect(settings.mode).toBe('blood')
})
