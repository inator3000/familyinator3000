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
import type { ImportRecord, User } from '../../src/api/contracts'
import { useAuthStore } from '../../src/stores/auth'
import ImportFlow from '../../src/components/imports/ImportFlow.vue'
import PeopleView from '../../src/views/people/PeopleView.vue'
import { path, requests } from '../support/sources'

const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
const READY = '019f0000-0000-7000-8000-0000000000i1'
const DONE = '019f0000-0000-7000-8000-0000000000i2'

function preview() {
  return {
    file: {
      gedcom_name: 'kovalenko.ged',
      is_zip: false,
      gedcom_bytes: 2048,
      gedcom_version: '5.5.1',
      program: 'MyHeritage Family Tree Builder',
      program_version: '8.0',
      encoding: 'windows-1251',
      encoding_label: 'Windows-1251 (Cyrillic)',
      declared_charset: 'ANSI',
      encoding_reason: 'detected',
      lines: 120,
    },
    counts: {
      people: 214,
      families: 68,
      events: 512,
      sources: 143,
      repositories: 2,
      citations: 300,
      notes: 40,
      media_files: 96,
      media_links: 120,
      places: 30,
    },
    media: { present: 35, missing: 61, too_large: 0, missing_examples: ['C:\\FTB\\Photos\\a.jpg'] },
    places: {
      distinct: 18,
      matched: 3,
      new: 15,
      places_to_create: 20,
      matched_examples: [],
      new_examples: [],
    },
    living: { count: 23, examples: [] },
    duplicates: { count: 3, examples: ['Kateryna Marchenko (b. 1895) — already in the archive'] },
    conflicts: { count: 7, examples: ['Mykola Kovalenko: birth'] },
    custom_tags: [{ tag: '_UID', count: 214 }],
    custom_tag_total: 214,
    patronymics_split: 0,
    warnings: [{ code: 'date_as_phrase', count: 4, examples: ['@I3@ BIRT: 1750/51'] }],
    first_person: 'Mykola Kovalenko',
    encodings: ['utf-8', 'windows-1251', 'windows-1252'],
  }
}

function job(fields: Partial<ImportRecord> = {}): ImportRecord {
  return {
    id: READY,
    status: 'ready',
    file_name: 'kovalenko.ged',
    size_bytes: 2048,
    encoding: null,
    preview: preview(),
    result: {},
    done: 0,
    total: 500,
    cancel_requested: false,
    error: null,
    created_at: '2026-10-20T02:00:00Z',
    created_by: 'jordan',
    finished_at: null,
    undone_at: null,
    undone_by: null,
    ...fields,
  } as ImportRecord
}

const UNTOUCHED = {
  person: 0,
  family: 0,
  event: 0,
  place: 0,
  source: 0,
  repository: 0,
  media: 0,
  merged: 0,
  home: 0,
}

const finished = (changed = UNTOUCHED) =>
  job({
    id: DONE,
    status: 'done',
    result: { people: 214, families: 68, sources: 143, first_person_id: 'p1' },
    done: 500,
    changed,
  })

let undoAnswer: () => Response

let list: ImportRecord[]
let undoCounts: () => Promise<Response>

const sent = (method: string, route: string) =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )

function buttons(label: RegExp): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) =>
      !b.closest('dialog:not([open])') &&
      label.test(b.textContent?.replace(/\s+/g, ' ').trim() ?? ''),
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

describe('the import popup', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    list = [job(), finished()]
    undoCounts = async () =>
      Response.json({
        person: 214,
        family: 68,
        event: 512,
        source: 143,
        repository: 0,
        place: 20,
        media: 35,
        missing_media: 61,
        available: true,
        reason: null,
        changed: UNTOUCHED,
      })
    undoAnswer = () => Response.json({ ...finished(), status: 'undoing' })
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const route = path(input)
      const method = init?.method ?? 'GET'
      if (route === '/imports') return Response.json({ items: list })
      if (route === '/missing-media') return Response.json({ items: [], total: 0, link_total: 0 })
      if (route === '/people') return Response.json({ items: [], total: 0, next_cursor: null })
      if (route === `/imports/${DONE}/undo` && method === 'GET') return undoCounts()
      if (route === `/imports/${DONE}/undo`) return undoAnswer()
      if (route === `/imports/${DONE}`) return Response.json(list.find((item) => item.id === DONE))
      if (route === `/imports/${READY}/start`) return Response.json(job({ status: 'queued' }))
      if (route === `/imports/${READY}/cancel`)
        return Response.json(job({ status: 'running', cancel_requested: true }))
      if (route === `/imports/${READY}/encoding`)
        return Response.json(job({ encoding: 'windows-1252' }))
      if (route === `/imports/${READY}`) return Response.json(job({ status: 'running', done: 250 }))
      return Response.json({}, { status: 404 })
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    signInAs('owner')
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
  })

  // The import is a popup on People; the old address opens it there.
  async function visit() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/import', redirect: { path: '/people', query: { import: '1' } } },
        { path: '/people', component: PeopleView },
        { path: '/tree', component: { template: '<p>tree</p>' } },
      ],
    })
    await router.push('/import')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  it('reviews a previewed file before anything is written', async () => {
    await visit()
    const text = document.body.textContent ?? ''
    expect(text).toContain('Parsed and ready to review')
    expect(text).toContain('61 of 96 media files are missing')
    expect(text).toContain('3 possible duplicates')
    expect(text).toContain('7 date conflicts')
    expect(text).toContain('4 dates kept as written')
    expect(text).toContain('The file says ANSI, but its bytes are Windows-1251 (Cyrillic).')
    expect(sent('POST', `/imports/${READY}/start`)).toHaveLength(0)
  })

  it('names the dates it read from a local form, with the examples', async () => {
    const local = {
      code: 'date_local_form',
      count: 2,
      examples: ['@I5@ BIRT: 07.07.2012 → 7 Jul 2012'],
    }
    list = [
      job({ preview: { ...preview(), warnings: [...preview().warnings, local] } }),
      finished(),
    ]
    await visit()
    const text = document.body.textContent ?? ''
    expect(text).toContain('2 dates in a local form')
    expect(text).toContain('@I5@ BIRT: 07.07.2012 → 7 Jul 2012')
    expect(text).not.toContain('date local form')
  })

  it('starts the import once however often it is clicked', async () => {
    await visit()
    const [button] = buttons(/^Import 214 people$/)
    button!.click()
    button!.click()
    await flushPromises()
    expect(sent('POST', `/imports/${READY}/start`)).toHaveLength(1)
    expect(document.body.textContent).toContain('Importing')
  })

  it('asks which claim to keep where two families of a couple disagree, and starts with it', async () => {
    // The review asks, the import keeps the answer.
    const disagreement = {
      child: '@I3@',
      child_name: 'Іван Гуменюк',
      parent: '@I1@',
      parent_name: 'Василь Гуменюк',
      claims: ['birth', 'adopted'] as ('birth' | 'adopted')[],
      chosen: 'birth' as const,
    }
    list = [job({ preview: { ...preview(), relation_conflicts: [disagreement] } }), finished()]
    await visit()
    const text = document.body.textContent ?? ''
    expect(text).toContain('Families that disagree')
    expect(text).toContain('Іван Гуменюк, child of Василь Гуменюк')
    const radios = [...document.body.querySelectorAll<HTMLElement>('[role="radio"]')].filter(
      (radio) => ['Birth', 'Adopted'].includes(radio.textContent?.trim() ?? ''),
    )
    expect(radios.map((radio) => radio.getAttribute('aria-checked'))).toEqual(['true', 'false'])
    radios[1]!.click()
    await flushPromises()
    buttons(/^Import 214 people$/)[0]!.click()
    await flushPromises()
    const [request] = sent('POST', `/imports/${READY}/start`)
    expect(await request!.json()).toEqual({
      relations: [{ child: '@I3@', parent: '@I1@', relation: 'adopted' }],
    })
  })

  it('reads the file again in the character set picked', async () => {
    await visit()
    const view = wrapper!.findComponent(ImportFlow)
    const review = view.findComponent({ name: 'ImportReview' })
    review.vm.$emit('encoding', 'windows-1252')
    await flushPromises()
    const [request] = sent('POST', `/imports/${READY}/encoding`)
    expect(await request!.json()).toEqual({ encoding: 'windows-1252' })
  })

  it('names files skipped at the archive media limit in history', async () => {
    list = [
      job(),
      { ...finished(), result: { media_skipped: 2, skipped_names: ['one.jpg', 'two.jpg'] } },
    ]
    await visit()
    expect(document.body.textContent).toContain('Media limit: 2 files skipped')
    expect(document.body.textContent).toContain('one.jpg, two.jpg')
  })

  it('shows the progress of a running import and asks it to stop', async () => {
    list = [job({ status: 'running', done: 125 }), finished()]
    await visit()
    expect(document.body.textContent).toContain('25% · 125 of 500 records')
    buttons(/^Cancel$/)[0]!.click()
    await flushPromises()
    expect(sent('POST', `/imports/${READY}/cancel`)).toHaveLength(1)
    expect(document.body.textContent).toContain('Stopping and removing what was written')
  })

  it('follows a running import each second and stops once People is left', async () => {
    vi.useFakeTimers()
    list = [job({ status: 'running', done: 125 }), finished()]
    await visit()
    await vi.advanceTimersByTimeAsync(1000)
    expect(sent('GET', `/imports/${READY}`)).toHaveLength(1)
    expect(document.body.textContent).toContain('50% · 250 of 500 records')
    // Left while the next poll is in flight: nothing polls after it.
    vi.advanceTimersByTime(1000)
    wrapper!.unmount()
    wrapper = null
    await vi.advanceTimersByTimeAsync(5000)
    expect(sent('GET', `/imports/${READY}`)).toHaveLength(2)
  })

  it('names what an undo deletes and leaves out what it would not touch', async () => {
    await visit()
    const undo = buttons(/Undo this import/)
    // Only the finished import offers it; the previewed one is not in the history.
    expect(undo).toHaveLength(1)
    undo[0]!.click()
    await flushPromises()
    const text = document.body.textContent ?? ''
    expect(text).toContain(
      'This deletes 214 people, 68 families, 512 events, 143 sources, 20 places',
    )
    expect(text).not.toContain('0 repositories')
    buttons(/^Undo import$/)[0]!.click()
    buttons(/^Undo import$/)[0]?.click()
    await flushPromises()
    expect(sent('POST', `/imports/${DONE}/undo`)).toHaveLength(1)
  })

  it('offers no undo once the import was touched, and says what changed', async () => {
    list = [finished({ ...UNTOUCHED, person: 3, family: 1, merged: 1 })]
    await visit()
    expect(buttons(/Undo this import/)).toHaveLength(0)
    expect(document.body.textContent).toContain(
      'Undo is off: 3 people and 1 family from this file were changed since and its people took part in 1 merge. Remove or merge them by hand.',
    )
  })

  it('says what changed when the import was touched after the confirmation counted', async () => {
    await visit()
    buttons(/Undo this import/)[0]!.click()
    await flushPromises()
    const touched = { ...UNTOUCHED, event: 1 }
    list = [job(), finished(touched)]
    undoAnswer = () =>
      Response.json(
        { detail: { code: 'import.changed', message: 'changed', params: touched } },
        { status: 409 },
      )
    buttons(/^Undo import$/)[0]!.click()
    await flushPromises()
    const text = document.body.textContent ?? ''
    expect(text).toContain('Undo is off: 1 event from this file was changed since.')
    expect(buttons(/^Undo import$/)[0]!.disabled).toBe(true)
    expect(buttons(/Undo this import/)).toHaveLength(0)
  })

  it('drops counts that arrive after the confirmation was closed', async () => {
    let release: (value: Response) => void = () => {}
    undoCounts = () => new Promise((resolve) => (release = resolve))
    await visit()
    buttons(/Undo this import/)[0]!.click()
    await flushPromises()
    buttons(/^Cancel$/)[0]!.click()
    await flushPromises()
    release(
      Response.json({
        person: 1,
        family: 0,
        event: 0,
        source: 0,
        repository: 0,
        place: 0,
        media: 0,
        missing_media: 0,
      }),
    )
    await flushPromises()
    expect(document.body.textContent).not.toContain('This deletes 1 person')
  })

  it('gives a viewer no import or undo', async () => {
    signInAs('viewer')
    list = [finished()]
    await visit()
    expect(buttons(/Undo this import/)).toHaveLength(0)
    expect(document.body.querySelector('input[type=file]')).toBeNull()
    expect(document.body.textContent).toContain('Only owners and editors import')
  })
})
