import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  globalThis.URL.createObjectURL = () => 'blob:picture'
  globalThis.URL.revokeObjectURL = () => {}
  return { fetcher }
})

import { setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import MediaEditDrawer from '../../src/components/MediaEditDrawer.vue'
import MediaLinkDrawer from '../../src/components/MediaLinkDrawer.vue'
import MediaViewer from '../../src/components/MediaViewer.vue'
import { path, requests } from '../support/sources'

// Fictional people and photos.
const OKSANA = '01a1556d-2276-7528-824d-ed9b3df10001'
const ids = ['M1', 'M2', 'M3', 'M4', 'M5']
const titles: Record<string, string> = {
  M1: 'Harvest at Hlyboke, 1952',
  M2: 'Oksana at the well',
  M3: 'The school choir, 1961',
  M4: 'Wedding at the church gate',
  M5: 'A letter from Kharkiv',
}

function record(id: string, fields: Record<string, unknown> = {}) {
  return {
    id,
    kind: 'photo',
    title: titles[id],
    date: { display: '1952' },
    place: null,
    content_type: 'image/jpeg',
    width: 1600,
    height: 1200,
    thumbnail_url: `/api/media/${id}/thumbnail`,
    preview_url: `/api/media/${id}/preview`,
    file_url: `/api/media/${id}/file`,
    links: [
      {
        id: `L-${id}`,
        target: { kind: 'person', id: OKSANA, label: 'Oksana Hrytsenko', detail: null },
        position: 0,
        region: null,
      },
      {
        id: `E-${id}`,
        target: { kind: 'event', id: 'E1', label: 'Birth · 1931', detail: null },
        position: 0,
        region: null,
      },
    ],
    created_at: '2026-10-20T00:00:00Z',
    description: `About ${titles[id]}.`,
    file_name: `${id}.jpg`,
    size_bytes: 1000,
    uploaded_by: null,
    portraits: [],
    updated_at: '2026-10-20T00:00:00Z',
    ...fields,
  }
}
// What a caller holds already: the gallery's or the card's tiles.
const tiles = ids.map((id) => ({
  id,
  title: titles[id]!,
  thumbnail_url: `/api/media/${id}/thumbnail`,
  preview_url: `/api/media/${id}/preview`,
  content_type: 'image/jpeg',
}))

let answers: Record<string, (request: Request) => unknown>
const sent = (route: string, method = 'GET') =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => path(request.url) === route && request.method === method,
  )
const dialog = () => document.body.querySelector<HTMLElement>('[role="dialog"]')!
const named = (label: string) =>
  [...document.body.querySelectorAll('button')].filter(
    (b) => b.getAttribute('aria-label') === label || b.textContent?.trim() === label,
  )
// The newest match: a closed confirmation may still be leaving.
const press = async (label: string) => {
  const button = named(label).at(-1)
  if (!button) throw new Error(`no button "${label}"`)
  button.click()
  await flushPromises()
}

beforeEach(() => {
  document.body.innerHTML = ''
  localStorage.clear()
  mocks.fetcher.mockReset()
  answers = {}
  for (const id of ids) {
    answers[`GET /media/${id}`] = () => record(id)
    answers[`GET /media/${id}/preview`] = () => new Response(new Blob(['x']))
    answers[`GET /media/${id}/thumbnail`] = () => new Response(new Blob(['x']))
    answers[`GET /media/${id}/file`] = () => new Response(new Blob(['x']))
  }
  answers['GET /people'] = () => ({ items: [], total: 0, has_more: false, next_cursor: null })
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(String(input), init)
    const answer = await answers[`${request.method} ${path(request.url)}`]?.(request)
    if (answer === undefined) return Response.json({ detail: 'not mocked' }, { status: 500 })
    return answer instanceof Response ? answer : Response.json(answer)
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  signInAs('owner')
})

function signInAs(role: 'owner' | 'editor' | 'viewer') {
  const workspace = '019f0000-0000-7000-8000-0000000000w1'
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'tester',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: workspace, kind: 'personal', name: 'Personal', role }],
    default_workspace_id: workspace,
  } as unknown as User)
}

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function open(props: Record<string, unknown> = {}) {
  wrapper = mount(MediaViewer, {
    props: { ids, media: tiles, index: 0, ...props },
    attachTo: document.body,
    global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
  })
  await flushPromises()
}

describe('the photo viewer', () => {
  it('opens Edit and Link to… over itself, and stays open under them', async () => {
    await open()
    await press('Edit')
    const edit = wrapper!.findComponent(MediaEditDrawer)
    expect(edit.props('show')).toBe(true)
    expect(edit.props('media')).toMatchObject({ id: 'M1' })
    await edit.vm.$emit('update:show', false)
    await press('Link to…')
    const link = wrapper!.findComponent(MediaLinkDrawer)
    expect(link.props('show')).toBe(true)
    expect(link.props('media')).toMatchObject({ id: 'M1' })
    expect(wrapper!.props('index')).toBe(0)
    expect(wrapper!.emitted('update:index')).toBeUndefined()
  })

  it('downloads the original under its file name', async () => {
    // The save itself is the browser's: a click on a link with the file's name.
    const saved: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      saved.push(this.download)
    })
    await open()
    expect(sent('/media/M1/file')).toHaveLength(0)
    await press('Download')
    expect(sent('/media/M1/file')).toHaveLength(1)
    expect(saved).toEqual(['M1.jpg'])
  })

  it('asks in a dialog before it deletes, naming what goes with the file, and deletes once', async () => {
    answers['DELETE /media/M1'] = () => ({ ok: true, links: 2, portraits: 1 })
    answers['GET /media/M1'] = () => record('M1', { portraits: [OKSANA] })
    await open()

    await press('Delete')
    const confirm = [...document.body.querySelectorAll('[role="dialog"]')].find((d) =>
      d.textContent?.includes('The file goes for good.'),
    )
    expect(confirm?.textContent).toContain('It comes off Oksana Hrytsenko and Birth · 1931.')
    expect(confirm?.textContent).toContain("Oksana Hrytsenko's portrait is cut from it")
    expect(sent('/media/M1', 'DELETE')).toHaveLength(0)

    await press('Cancel')
    expect(sent('/media/M1', 'DELETE')).toHaveLength(0)
    expect(wrapper!.emitted('deleted')).toBeUndefined()

    await press('Delete')
    await press('Delete for good')
    expect(sent('/media/M1', 'DELETE')).toHaveLength(1)
    expect(wrapper!.emitted('deleted')).toEqual([['M1']])
    expect(wrapper!.emitted('update:index')).toEqual([[null]])
  })

  it('downloads on a phone too', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    happy.setViewport({ width: 390, height: 844 })
    try {
      await open()
      await press('Download')
      expect(sent('/media/M1/file')).toHaveLength(1)
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  it("offers Set as portrait only on that person's page", async () => {
    await open()
    expect(named('Set as portrait')).toHaveLength(0)
    wrapper!.unmount()
    document.body.innerHTML = ''

    await open({ portraitFor: { id: OKSANA, name: 'Oksana' } })
    await press('Set as portrait')
    expect(wrapper!.emitted('portrait')?.[0]?.[0]).toMatchObject({ id: 'M1' })
  })

  it('removes the portrait of the person whose page it is', async () => {
    answers[`DELETE /people/${OKSANA}/portrait`] = () => ({ ok: true })
    answers['GET /media/M1'] = () => record('M1', { portraits: [OKSANA] })
    await open({ portraitFor: { id: OKSANA, name: 'Oksana' } })
    expect(named('Change portrait')).toHaveLength(1)
    await press('Remove portrait')
    expect(sent(`/people/${OKSANA}/portrait`, 'DELETE')).toHaveLength(1)
  })

  it('offers a viewer of the workspace nothing that changes the archive', async () => {
    signInAs('viewer')
    await open({ portraitFor: { id: OKSANA, name: 'Oksana' } })
    for (const label of [
      'Edit',
      'Link to…',
      'Set as portrait',
      'Change portrait',
      'Remove portrait',
      'Delete',
    ]) {
      expect(named(label)).toHaveLength(0)
    }
    expect(document.body.querySelector('[aria-label^="Unlink"]')).toBeNull()
    expect(named('Download')).toHaveLength(1)
  })

  it('keeps the info of the photo on screen while the next one loads', async () => {
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    await open({ ids: ['M1', 'M2', 'M3', 'M4'], index: 0 })
    // A jump past the neighbours (the filmstrip): M3's record is not loaded ahead.
    answers['GET /media/M3'] = async () => {
      await held
      return record('M3')
    }
    expect(dialog().textContent).toContain('About Harvest at Hlyboke, 1952.')

    await wrapper!.setProps({ index: 2 })
    await flushPromises()
    // No spinner and no empty panel: the first photo's details stay.
    expect(dialog().textContent).toContain('Harvest at Hlyboke, 1952')
    expect(dialog().textContent).toContain('About Harvest at Hlyboke, 1952.')
    expect(dialog().textContent).toContain('Oksana Hrytsenko')
    expect(dialog().querySelector('.n-spin, [aria-busy="true"]')).toBeNull()

    release()
    await flushPromises()
    expect(dialog().textContent).toContain('About The school choir, 1961.')
    expect(dialog().textContent).not.toContain('About Harvest at Hlyboke, 1952.')
  })

  it('closes when the item on screen leaves the list, and stays closed when it comes back', async () => {
    await open({
      ids: ['M1', 'M2'],
      index: 1,
      'onUpdate:index': (next: number | null) => wrapper!.setProps({ index: next }),
    })
    expect(dialog().textContent).toContain('About Oksana at the well.')

    // Unlinked from the event whose page this is: the caller's list shrinks.
    await wrapper!.setProps({ ids: ['M1'] })
    await flushPromises()
    expect(wrapper!.emitted('update:index')).toEqual([[null]])

    await wrapper!.setProps({ ids: ['M1', 'M2'] })
    await flushPromises()
    expect(wrapper!.props('index')).toBeNull()
    expect(document.body.querySelector('[role="dialog"]')?.textContent ?? '').not.toContain(
      'Oksana at the well',
    )
  })

  it('loads the neighbours ahead, so a step shows the next one at once', async () => {
    await open({ index: 1 })
    expect(sent('/media/M1')).toHaveLength(1)
    expect(sent('/media/M3')).toHaveLength(1)
    expect(sent('/media/M4')).toHaveLength(0)

    dialog().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    await flushPromises()
    expect(dialog().textContent).toContain('About The school choir, 1961.')
    expect(sent('/media/M3')).toHaveLength(1)
  })

  it("shows every item in the filmstrip from the caller's tiles, without loading each", async () => {
    await open()
    const strip = dialog().querySelector('[role="list"][aria-label="Photos"]')
    expect(
      [...(strip?.querySelectorAll('button') ?? [])].map((b) => b.getAttribute('aria-label')),
    ).toEqual(ids.map((id) => titles[id]))
    expect(strip?.querySelectorAll('button img')).toHaveLength(ids.length)
    // The one on screen and its two neighbours, not the rest.
    expect(sent('/media/M3')).toHaveLength(0)
    expect(sent('/media/M4')).toHaveLength(0)
  })
})
