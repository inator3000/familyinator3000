import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { ImportRecord, MissingMediaList, User } from '../../src/api/contracts'
import { useAuthStore } from '../../src/stores/auth'
import PeopleView from '../../src/views/people/PeopleView.vue'
import { path, requests } from '../support/sources'
import { whileAnImportRuns } from '../support/archiveBusy'
import { device } from '../support/tooltips'

const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
const RUNNING = '019f0000-0000-7000-8000-0000000000i1'
const TARAS = '019f0000-0000-7000-8000-0000000000p1'
const SOURCE = '019f0000-0000-7000-8000-0000000000s1'
const M1 = '019f0000-0000-7000-8000-0000000000m1'
const M2 = '019f0000-0000-7000-8000-0000000000m2'

function running(): ImportRecord {
  return {
    id: RUNNING,
    status: 'running',
    file_name: 'bilyk.ged',
    size_bytes: 2048,
    encoding: null,
    preview: null,
    result: {},
    done: 125,
    total: 500,
    cancel_requested: false,
    error: null,
    created_at: '2026-10-20T02:00:00Z',
    created_by: 'jordan',
    finished_at: null,
    undone_at: null,
    undone_by: null,
  } as unknown as ImportRecord
}

function missingFiles(): MissingMediaList {
  return {
    items: [
      {
        id: M1,
        import_id: RUNNING,
        path: 'C:\\Albums\\Bilyk\\taras.jpg',
        title: null,
        reason: 'not_in_upload',
        links: 2,
        targets: [
          { kind: 'person', id: TARAS, label: 'Taras Bilyk', detail: null, person_id: TARAS },
          {
            kind: 'event',
            id: '019f0000-0000-7000-8000-0000000000e1',
            label: 'Birth · 1901',
            detail: 'Taras Bilyk',
            person_id: TARAS,
          },
        ],
      },
      {
        id: M2,
        import_id: RUNNING,
        path: 'photos/parish-page.jpg',
        title: null,
        reason: 'not_in_upload',
        links: 1,
        targets: [
          {
            kind: 'source',
            id: SOURCE,
            label: 'S1 · Parish book of Zelenyi Hai',
            detail: null,
            person_id: null,
          },
        ],
      },
    ],
    total: 2,
    link_total: 3,
  }
}

function finishedRun(): ImportRecord {
  return {
    ...running(),
    status: 'done',
    done: 500,
    result: { people: 3, families: 1, events: 4, sources: 0, first_person_id: TARAS },
    finished_at: '2026-10-20T02:05:00Z',
  } as unknown as ImportRecord
}

// The Modal without its transition: shown or gone at once.
const InstantModal = {
  props: { show: Boolean, title: { type: String, default: '' } },
  emits: ['update:show'],
  template: `<div v-if="show" role="dialog" :aria-label="title">
    <button type="button" aria-label="Close" @click="$emit('update:show', false)">×</button>
    <slot /><slot name="footer" />
  </div>`,
}

let jobs: ImportRecord[]
let missing: MissingMediaList

const sent = (method: string, route: string) =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )

function buttons(label: RegExp, scope: ParentNode = document.body): HTMLButtonElement[] {
  return [...scope.querySelectorAll('button')].filter((b) =>
    label.test(b.getAttribute('aria-label') ?? b.textContent?.replace(/\s+/g, ' ').trim() ?? ''),
  )
}

// The import popup, by its accessible name (the phone's "..." sheet is a dialog too).
function importDialog(): HTMLElement | null {
  return (
    [...document.body.querySelectorAll<HTMLElement>('dialog[open], [role="dialog"]')].find(
      (dialog) => {
        const labelledBy = dialog.getAttribute('aria-labelledby')
        const name = labelledBy
          ? document.getElementById(labelledBy)?.textContent
          : dialog.getAttribute('aria-label')
        return name?.trim() === 'Import GEDCOM'
      },
    ) ?? null
  )
}

function signInAs(role: 'owner' | 'editor' | 'viewer') {
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'jordan',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
}

function answerTheNetwork() {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const route = path(input)
    const method = init?.method ?? 'GET'
    if (route === '/people') return Response.json({ items: [], total: 0, next_cursor: null })
    if (route === '/imports') return Response.json({ items: jobs })
    if (route === `/imports/${RUNNING}`) return Response.json(running())
    if (route === `/imports/${RUNNING}/cancel`) return Response.json(running())
    if (route === '/missing-media' && method === 'DELETE') {
      const deleted = missing.total
      missing = { items: [], total: 0, link_total: 0 }
      return Response.json({ deleted })
    }
    if (route === '/missing-media') return Response.json(missing)
    if (route === '/missing-media/undecided')
      return Response.json({ photos: [], total: 0, names: [] })
    const one = /^\/missing-media\/(.+)$/.exec(route)
    if (one && method === 'DELETE') {
      const gone = missing.items.find((item) => item.id === one[1])
      missing = {
        items: missing.items.filter((item) => item.id !== one[1]),
        total: missing.total - 1,
        link_total: missing.link_total - (gone?.links ?? 0),
      }
      return Response.json({ deleted: 1 })
    }
    return Response.json({}, { status: 404 })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  signInAs('owner')
}

describe('the import on People', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: Router

  beforeEach(() => {
    jobs = []
    missing = { items: [], total: 0, link_total: 0 }
    answerTheNetwork()
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
    window.happyDOM?.setViewport({ width: 1024, height: 768 })
  })

  // `instant`: popups open and close without the Modal's transition, which never
  // ends under happy-dom, so a closed popup's content really goes.
  async function visit(address = '/people', instant = false) {
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/people', component: PeopleView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
        { path: '/sources/:id', component: { template: '<p>source</p>' } },
      ],
    })
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      {
        global: { plugins: [router], stubs: instant ? { Modal: InstantModal } : {} },
        attachTo: document.body,
      },
    )
    await flushPromises()
  }

  it('opens from an icon button in the header, named for screen readers', async () => {
    await visit()
    expect(importDialog()).toBeNull()
    const [open] = buttons(/^Import GEDCOM$/)
    expect(open).toBeDefined()
    expect(open!.querySelector('svg')).not.toBeNull()
    open!.click()
    await flushPromises()
    expect(importDialog()?.textContent).toContain('Drop a GEDCOM file or a ZIP here')
  })

  describe('a finished import whose file had possible duplicates', () => {
    /** How many the file had by the preview, and how many the archive has now. */
    let found = 2
    let now = 2
    beforeEach(() => {
      found = 2
      now = 2
      const rest = mocks.fetcher.getMockImplementation()!
      mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
        const url = new URL(
          String(input instanceof Request ? input.url : input),
          'https://family.test',
        )
        return path(input) === '/people' && url.searchParams.get('research') === 'duplicates'
          ? Response.json({ items: [], total: now, has_more: false, next_cursor: null })
          : rest(input, init)
      })
    })
    /** Closed while it ran, opened again after it ended. */
    async function finish(address = '/people?import=1') {
      jobs = [running()]
      await visit(address, true)
      jobs = [
        {
          ...finishedRun(),
          preview: { duplicates: { count: found, examples: [] } },
        } as unknown as ImportRecord,
      ]
      buttons(/^Close$/)[0]!.click()
      await flushPromises()
      buttons(/^Import GEDCOM$/)[0]!.click()
      await flushPromises()
      expect(importDialog()?.textContent).toContain('Imported')
    }
    const link = () => buttons(/possible duplicates?$/)[0]

    it('leads to them in the list, without the filters that were on', async () => {
      await finish('/people?import=1&sex=male&q=Ivan&close=true')
      expect(link()?.textContent?.trim()).toBe('See 2 possible duplicates')
      link()!.click()
      await flushPromises()
      await vi.waitFor(() =>
        expect(router.currentRoute.value.query).toEqual({ research: 'duplicates' }),
      )
      expect(importDialog()).toBeNull()
      const asked = new URL(sent('GET', '/people').at(-1)!.url).searchParams
      expect([asked.get('research'), asked.get('sex'), asked.get('q'), asked.get('close')]).toEqual(
        ['duplicates', null, null, null],
      )
    })

    it('is about the import that is shown, not one whose answer comes late', async () => {
      const other = '019f0000-0000-7000-8000-0000000000i2'
      let release = () => {}
      const rest = mocks.fetcher.getMockImplementation()!
      mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
        if (String(input instanceof Request ? input.url : input).includes('research=duplicates'))
          await new Promise<void>((resolve) => (release = resolve))
        return rest(input, init)
      })
      await finish()
      const flow = wrapper!.findComponent({ name: 'ImportFlow' })
      const next = {
        ...finishedRun(),
        id: other,
        preview: { duplicates: { count: 0, examples: [] } },
      }
      jobs = [next as unknown as ImportRecord, ...jobs]
      flow.vm.$emit('update:current', other)
      ;(flow.vm as unknown as { adopt: (job: ImportRecord) => void }).adopt(jobs[0]!)
      await flushPromises()
      release()
      await flushPromises()
      expect(link()).toBeUndefined()
    })

    it('goes with the import it was about', async () => {
      const other = '019f0000-0000-7000-8000-0000000000i2'
      await finish()
      expect(link()).toBeDefined()
      const flow = wrapper!.findComponent({ name: 'ImportFlow' })
      const next = {
        ...finishedRun(),
        id: other,
        preview: { duplicates: { count: 0, examples: [] } },
      }
      ;(flow.vm as unknown as { adopt: (job: ImportRecord) => void }).adopt(
        next as unknown as ImportRecord,
      )
      flow.vm.$emit('update:current', other)
      await flushPromises()
      expect(link()).toBeUndefined()
    })

    it('has no button when none is left, or the check is off in Settings', async () => {
      now = 0
      await finish()
      expect(link()).toBeUndefined()
    })

    it('asks for no list when the file had none', async () => {
      found = 0
      await finish()
      expect(link()).toBeUndefined()
      expect(
        sent('GET', '/people').some((request) => request.url.includes('research=duplicates')),
      ).toBe(false)
    })
  })

  it('opens from the "..." menu on a phone', async () => {
    window.happyDOM?.setViewport({ width: 390, height: 844 })
    await visit()
    const [menu] = buttons(/^More people actions$/)
    expect(menu).toBeDefined()
    menu!.click()
    await flushPromises()
    const [row] = buttons(/Import GEDCOM/).filter((button) => button !== menu)
    row!.click()
    await flushPromises()
    expect(importDialog()?.textContent).toContain('Choose a file')
  })

  it('opens from the old address, which then drops the flag', async () => {
    await visit('/people?import=1')
    expect(importDialog()?.textContent).toContain('Drop a GEDCOM file or a ZIP here')
    expect(router.currentRoute.value.query.import).toBeUndefined()
  })

  it('is where the old /import address leads', async () => {
    const { router: app } = await import('../../src/router')
    await app.push('/import')
    expect(app.currentRoute.value.path).toBe('/people')
    expect(app.currentRoute.value.query.import).toBe('1')
  })

  it('keeps an import running when the popup closes and shows it again on reopening', async () => {
    jobs = [running()]
    await visit('/people?import=1', true)
    expect(importDialog()?.textContent).toContain('25% · 125 of 500 records')
    buttons(/^Close$/, importDialog()!)[0]!.click()
    await flushPromises()
    expect(importDialog()).toBeNull()
    expect(sent('POST', `/imports/${RUNNING}/cancel`)).toHaveLength(0)

    buttons(/^Import GEDCOM$/)[0]!.click()
    await flushPromises()
    // Opened again, it asks the server afresh and finds the job still running.
    expect(sent('GET', '/imports')).toHaveLength(2)
    expect(importDialog()?.textContent).toContain('25% · 125 of 500 records')
    expect(sent('POST', `/imports/${RUNNING}/cancel`)).toHaveLength(0)
  })

  it('shows the result of a run that ended while the popup was closed', async () => {
    jobs = [running()]
    await visit('/people?import=1', true)
    buttons(/^Close$/, importDialog()!)[0]!.click()
    await flushPromises()
    jobs = [finishedRun()]

    buttons(/^Import GEDCOM$/)[0]!.click()
    await flushPromises()
    expect(importDialog()?.textContent).toContain('Imported')
    expect(importDialog()?.textContent).toContain('Open the tree')
  })

  it('reads the people again when a run ended while the popup was closed', async () => {
    jobs = [running()]
    await visit('/people?import=1', true)
    buttons(/^Close$/, importDialog()!)[0]!.click()
    await flushPromises()
    const before = sent('GET', '/people').length
    jobs = [finishedRun()]

    buttons(/^Import GEDCOM$/)[0]!.click()
    await flushPromises()
    expect(sent('GET', '/people').length).toBeGreaterThan(before)
  })

  it('reads the people only once for a run that ended while closed', async () => {
    jobs = [running()]
    await visit('/people?import=1', true)
    buttons(/^Close$/, importDialog()!)[0]!.click()
    await flushPromises()
    jobs = [finishedRun()]
    buttons(/^Import GEDCOM$/)[0]!.click()
    await flushPromises()
    buttons(/^Close$/, importDialog()!)[0]!.click()
    await flushPromises()
    const told = sent('GET', '/people').length

    for (let round = 0; round < 3; round++) {
      buttons(/^Import GEDCOM$/)[0]!.click()
      await flushPromises()
      buttons(/^Close$/, importDialog()!)[0]!.click()
      await flushPromises()
    }
    expect(sent('GET', '/people')).toHaveLength(told)
  })
})

describe('the missing media files', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    jobs = []
    missing = missingFiles()
    answerTheNetwork()
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/people', component: PeopleView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
        { path: '/sources/:id', component: { template: '<p>source</p>' } },
      ],
    })
    await router.push('/people?import=1')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  function confirmDialog(): HTMLElement {
    const found = [
      ...document.body.querySelectorAll<HTMLElement>('dialog[open], [role="dialog"]'),
    ].find((dialog) =>
      document
        .getElementById(dialog.getAttribute('aria-labelledby') ?? '')
        ?.textContent?.startsWith('Delete '),
    )
    if (!found) throw new Error('no delete confirmation')
    return found
  }

  it('lists each file as the GEDCOM wrote it, with links to what it is shown with', async () => {
    await open()
    const list = document.body.querySelector('[aria-label="Missing media files"]')
    expect(list?.textContent).toContain('C:\\Albums\\Bilyk\\taras.jpg')
    expect(list?.textContent).toContain('photos/parish-page.jpg')
    const links = [...list!.querySelectorAll('a')].map((a) => [
      a.textContent?.trim(),
      a.getAttribute('href'),
    ])
    expect(links).toEqual([
      ['Taras Bilyk', `/people/${TARAS}`],
      ['Birth · 1901 (Taras Bilyk)', `/people/${TARAS}`],
      ['S1 · Parish book of Zelenyi Hai', `/sources/${SOURCE}`],
    ])
  })

  // A tap on a phone left the tooltip standing over the list.
  describe('a file’s Delete', () => {
    afterEach(() => vi.unstubAllGlobals())
    const remove = () => buttons(/^Delete parish-page\.jpg$/)[0]!

    it('is off while an import runs', async () => {
      await open()
      await whileAnImportRuns(() => {
        expect(remove().disabled).toBe(true)
      })
    })

    it('names the mouse action with a native Delete title', async () => {
      device({ hover: true })
      await open()
      expect(remove().title).toBe('Delete')
    })
  })

  it('deletes one file after a confirmation that names it', async () => {
    await open()
    buttons(/^Delete parish-page\.jpg$/)[0]!.click()
    await flushPromises()
    expect(confirmDialog().textContent).toContain('Delete the missing file parish-page.jpg?')
    expect(confirmDialog().textContent).toContain(
      'This forgets photos/parish-page.jpg, shown with S1 · Parish book of Zelenyi Hai.',
    )
    expect(sent('DELETE', `/missing-media/${M2}`)).toHaveLength(0)
    buttons(/^Delete file$/, confirmDialog())[0]!.click()
    await flushPromises()
    expect(sent('DELETE', `/missing-media/${M2}`)).toHaveLength(1)
    const text = document.body.textContent ?? ''
    expect(text).toContain('1 media file is missing')
    expect(text).not.toContain('photos/parish-page.jpg')
  })

  it('deletes every file after a confirmation that counts what goes', async () => {
    await open()
    buttons(/^Delete all$/)[0]!.click()
    await flushPromises()
    expect(confirmDialog().textContent).toContain(
      'This forgets 2 missing files and their 3 links to people, events and sources.',
    )
    buttons(/^Delete all$/, confirmDialog())[0]!.click()
    await flushPromises()
    expect(sent('DELETE', '/missing-media')).toHaveLength(1)
    expect(document.body.querySelector('[aria-label="Missing media files"]')).toBeNull()
    expect(document.body.textContent).not.toContain('media files are missing')
  })
})
