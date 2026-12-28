// While an import or undo of the archive runs, the archive is read-only: every page
// says «Import in progress — editing resumes when it finishes»
// with the import's progress, or «Undo in progress — …» during an undo, its edit actions
// are off, and a write that still meets the running job reads as that sentence and turns
// the notice on.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

const server = vi.hoisted(() => ({
  activity: { active: false, job: null, import_id: null, done: 0, total: 0 } as Record<
    string,
    unknown
  >,
  sourceWrites: 0,
  /** Set to hold the answers about an import, and to a save, until what it returns settles. */
  hold: null as (() => Promise<void>) | null,
}))
// The real API client runs; only the network under it is replaced.
vi.hoisted(() => {
  globalThis.fetch = async (input, init) => {
    const answer = respond(input, init)
    const about = String(input instanceof Request ? input.url : input)
    if (init?.method === 'POST' || about.includes('/imports/active')) await server.hold?.()
    return answer
  }
})

import { api } from '../../src/api/client'
import type { SourceInput } from '../../src/api/contracts'
import App from '../../src/App.vue'
import { useArchiveImportStore } from '../../src/stores/archiveImport'
import { useAuthStore } from '../../src/stores/auth'
import SourcesView from '../../src/views/sources/SourcesView.vue'
import { signInAs } from '../support/signIn'

const OTHER = '019f0000-0000-7000-8000-0000000000w2'
const SENTENCE = 'Import in progress — editing resumes when it finishes'

function respond(input: unknown, init?: RequestInit): Response {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  const method = (input instanceof Request ? input.method : init?.method) ?? 'GET'
  if (url.pathname === '/api/imports/active') return Response.json(server.activity)
  if (url.pathname === '/api/sources' && method === 'POST') {
    server.sourceWrites += 1
    return Response.json(
      { detail: { code: 'import.in_progress', message: SENTENCE, params: {} } },
      { status: 409 },
    )
  }
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  document.body.innerHTML = ''
  server.activity = { active: false, job: null, import_id: null, done: 0, total: 0 }
  server.sourceWrites = 0
  server.hold = null
})

async function openSources() {
  setActivePinia(createPinia())
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/sources', component: SourcesView },
      { path: '/:p(.*)*', component: { template: '<p />' } },
    ],
  })
  await router.push('/sources')
  signInAs('owner', [OTHER])
  // The active archive outlives a test: each starts in the first one.
  useAuthStore().setActiveWorkspace(String(useAuthStore().user?.default_workspace_id))
  wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
}

function addSourceButtons(): HTMLButtonElement[] {
  return [...document.body.querySelectorAll<HTMLButtonElement>('button')].filter(
    (button) => button.textContent?.trim() === 'Add source',
  )
}

describe('the archive while an import runs', () => {
  it('says so on the page with its progress and turns the edit actions off until it ends', async () => {
    server.activity = { active: true, job: 'import', import_id: 'j1', done: 120, total: 400 }
    await openSources()

    expect(document.body.textContent).toContain(SENTENCE)
    expect(document.body.textContent).toContain('30% · 120 of 400 records')
    expect(addSourceButtons().length).toBeGreaterThan(0)
    expect(addSourceButtons().every((button) => button.disabled)).toBe(true)

    server.activity = { active: false, job: null, import_id: null, done: 0, total: 0 }
    await useArchiveImportStore().refresh()
    await flushPromises()

    expect(document.body.textContent).not.toContain(SENTENCE)
    expect(addSourceButtons().every((button) => !button.disabled)).toBe(true)
  })

  it('says «Undo in progress» during an undo, without progress numbers', async () => {
    // A real undo keeps the import's counters.
    server.activity = { active: true, job: 'undo', import_id: 'j1', done: 4, total: 4 }
    await openSources()

    expect(document.body.textContent).toContain(
      'Undo in progress — editing resumes when it finishes',
    )
    expect(document.body.textContent).not.toContain(SENTENCE)
    expect(document.body.textContent).not.toContain('of 4 records')
  })

  it('reads a write that meets the import as the sentence, and turns the notice on', async () => {
    await openSources()
    expect(document.body.textContent).not.toContain(SENTENCE)

    addSourceButtons()[0]!.click()
    await flushPromises()
    const title = document.body.querySelector<HTMLInputElement>('input[aria-label="Source title"]')
    if (!title) throw new Error('no title input')
    title.value = 'Метрична книга Покровської церкви'
    title.dispatchEvent(new Event('input'))
    await flushPromises()
    // The import began meanwhile: the server answers 409 as it does then.
    server.activity = { active: true, job: 'import', import_id: 'j1', done: 5, total: 50 }
    // The drawer's own «Add source», after the page's.
    const save = addSourceButtons().at(-1)
    if (!save || save === addSourceButtons()[0]) throw new Error('no drawer button')
    save.click()
    await flushPromises()

    expect(server.sourceWrites).toBe(1)
    // The drawer says it, and so does the page's notice: twice, never a raw error.
    expect(document.body.textContent?.split(SENTENCE).length).toBe(3)
    expect(document.body.querySelector('.app-import-notice')?.textContent).toContain(SENTENCE)
    expect(document.body.textContent).toContain('10% · 5 of 50 records')
  })

  const IMPORTING = { active: true, job: 'import', import_id: 'j1', done: 5, total: 50 }
  const IDLE = { active: false, job: null, import_id: null, done: 0, total: 0 }
  const notice = () => document.body.querySelector('.app-import-notice')

  for (const [name, here, there] of [
    ['appears at once in an archive that is importing', IDLE, IMPORTING],
    ['is gone at once in an archive that is not', IMPORTING, IDLE],
  ] as const) {
    it(`the notice ${name} after a switch to it on the same page`, async () => {
      server.activity = here
      await openSources()
      expect(notice() !== null).toBe(here.active)

      server.activity = there
      useAuthStore().setActiveWorkspace(OTHER)
      expect(useAuthStore().activeWorkspaceId).toBe(OTHER)
      await flushPromises()

      expect(notice() !== null).toBe(there.active)
      expect(addSourceButtons().length).toBeGreaterThan(0)
      expect(addSourceButtons().every((button) => button.disabled === there.active)).toBe(true)
    })
  }

  /** Hold these requests from now on; each `answer()` lets the oldest go, with what the
   * server said when it was sent. */
  function holdAnswers() {
    const held: (() => void)[] = []
    server.hold = () => new Promise((resolve) => held.push(resolve))
    return async () => {
      const oldest = held.shift()
      if (!oldest) throw new Error('nothing was asked')
      oldest()
      await flushPromises()
    }
  }

  for (const [name, here, there] of [
    ['an importing archive to one that is not', IMPORTING, IDLE],
    ['one that is not to an importing archive', IDLE, IMPORTING],
  ] as const) {
    it(`an answer still on its way at a switch from ${name} is dropped, and the new one asked`, async () => {
      await openSources()
      const answer = holdAnswers()
      server.activity = here
      void useArchiveImportStore().refresh()
      await flushPromises()

      server.activity = there
      useAuthStore().setActiveWorkspace(OTHER)
      await flushPromises()
      await answer()
      expect(notice()).toBeNull()
      expect(addSourceButtons().every((button) => !button.disabled)).toBe(true)

      await answer()
      expect(notice() !== null).toBe(there.active)
      expect(addSourceButtons().every((button) => button.disabled === there.active)).toBe(true)
    })
  }

  it('a save refused by the archive left behind does not stop the new one', async () => {
    await openSources()
    const answer = holdAnswers()
    const save = api.createSource({ title: 'Метрична книга' } as SourceInput).catch(() => 'refused')
    await flushPromises()

    useAuthStore().setActiveWorkspace(OTHER)
    await flushPromises()
    await answer()

    expect(await save).toBe('refused')
    expect(notice()).toBeNull()
    expect(addSourceButtons().every((button) => !button.disabled)).toBe(true)
  })
})
