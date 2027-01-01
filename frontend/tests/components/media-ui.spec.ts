import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  globalThis.URL.createObjectURL = () => 'blob:picture'
  globalThis.URL.revokeObjectURL = () => {}
  return { fetcher }
})

import { FileDropzone, SelectChip } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse, type User } from '../../src/api/client'
import { uploadToken } from '../support/uploadToken'
import { useAuthStore } from '../../src/stores/auth'
import MediaStrip from '../../src/components/MediaStrip.vue'
import PersonPhotos from '../../src/components/PersonPhotos.vue'
import MediaEditDrawer from '../../src/components/MediaEditDrawer.vue'
import MediaLinkDrawer from '../../src/components/MediaLinkDrawer.vue'
import MediaViewer from '../../src/components/MediaViewer.vue'
import Portrait from '../../src/components/Portrait.vue'
import UploadDrawer from '../../src/components/UploadDrawer.vue'
import PhotosView from '../../src/views/photos/PhotosView.vue'
import { pressOutside } from '../support/modal'
import { path, requests } from '../support/sources'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'

const MYKOLA = '01a1556d-2276-7528-824d-ed9b3df1de3e'
const WEDDING = '01a1556d-0000-7000-8000-00000000aa01'
const STAMP = '2026-10-20T00:00:00Z'

function mediaRecord(fields: Record<string, unknown> = {}) {
  return {
    id: WEDDING,
    kind: 'photo',
    title: 'Wedding, Lubny, 1947',
    date: null,
    place: null,
    content_type: 'image/jpeg',
    width: 2400,
    height: 1600,
    thumbnail_url: `/api/media/${WEDDING}/thumbnail`,
    preview_url: `/api/media/${WEDDING}/preview`,
    file_url: `/api/media/${WEDDING}/file`,
    links: [
      {
        id: 'L1',
        target: { kind: 'person', id: MYKOLA, label: 'Mykola Kovalenko', detail: null },
        position: 0,
        region: null,
      },
      {
        id: 'L2',
        target: { kind: 'event', id: 'E1', label: 'Marriage · 1947', detail: 'Mykola & Hanna' },
        position: 0,
        region: null,
      },
    ],
    created_at: STAMP,
    description: null,
    file_name: 'wedding.jpg',
    size_bytes: 1000,
    uploaded_by: null,
    portraits: [MYKOLA],
    updated_at: STAMP,
    ...fields,
  }
}

const page = (items: unknown[] = []) => ({
  items,
  total: items.length,
  has_more: false,
  next_cursor: null,
})
const sent_ = (route: string) => sent(route).length
const sent = (route: string, method = 'GET') =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => path(request.url) === route && request.method === method,
  )
// A button by its text, or an icon button by its name.
const buttons = (label: string) =>
  [...document.body.querySelectorAll('button')].filter(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
// The viewer's own actions, in its top row.
const viewerActions = () =>
  [...document.body.querySelectorAll('dialog[open] [data-action]')].map((b) =>
    b.getAttribute('aria-label'),
  )

let answers: Record<string, (request: Request) => unknown>

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  answers = {
    'GET /media': () => page([mediaRecord()]),
    [`GET /media/${WEDDING}`]: () => mediaRecord(),
    [`DELETE /media/${WEDDING}`]: () => ({ ok: true, links: 2, portraits: 1 }),
    [`GET /media/${WEDDING}/preview`]: () => new Response(new Blob(['x'])),
    [`GET /media/${WEDDING}/thumbnail`]: () => new Response(new Blob(['x'])),
    'GET /portraits/P1': () => new Response(new Blob(['x'])),
    'GET /people': () => page([]),
    'GET /places': () => page([]),
    [`GET /people/${MYKOLA}`]: () => ({ id: MYKOLA, display_name: 'Mykola Kovalenko' }),
  }
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(String(input), init)
    const key = `${request.method} ${path(request.url)}`
    const answer = await answers[key]?.(request)
    if (answer === undefined) return Response.json({ detail: 'not mocked' }, { status: 500 })
    return answer instanceof Response ? answer : Response.json(answer)
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: uploadToken() })
  signInAs('owner')
})

const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'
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

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('the gallery', () => {
  async function visit(address: string) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/photos', component: PhotosView },
        { path: '/people/:id', component: { template: '<p>person</p>' } },
        { path: '/sources/:id', component: { template: '<p>source</p>' } },
      ],
    })
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    return router
  }

  // A failed load showed its message and nothing to do about it.
  it('offers «Try again» when the photos could not be loaded, and loads them again', async () => {
    failOnce(mocks.fetcher, '/media')
    await visit('/photos')
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/media')).toBe(2)
  })

  it('asks for the kind, person, place and decade the address names', async () => {
    await visit(`/photos?kind=scan&person=${MYKOLA}&decade=1940&unlinked=1`)
    const query = new URL(sent('/media').at(-1)!.url).searchParams
    expect(query.get('kind')).toBe('scan')
    expect(query.get('person_id')).toBe(MYKOLA)
    expect(query.get('year_from')).toBe('1940')
    expect(query.get('year_to')).toBe('1949')
    expect(query.get('unlinked')).toBe('true')
  })

  it('keeps the phone Upload action behind its dialog, where the browser returns the focus', async () => {
    const media = window.matchMedia('(max-width: 767px)')
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    await visit('/photos')
    const action = document.body.querySelector<HTMLButtonElement>('.ik-page-action--floating')
    expect(action?.getAttribute('aria-label')).toBe('Upload')
    action!.click()
    await flushPromises()
    expect(document.body.querySelector('dialog[open]')).not.toBeNull()
    expect(action!.isConnected).toBe(true)
  })

  // An iPhone's photo copied to a computer is a HEIC: it was dropped without a word.
  it('names a file the upload does not take, and says what to do with a HEIC', async () => {
    await visit('/photos')
    buttons('Upload')[0]!.click()
    await flushPromises()
    const input = document.body.querySelector<HTMLInputElement>('dialog[open] input[type="file"]')!
    Object.defineProperty(input, 'files', {
      configurable: true,
      value: [new File(['x'], 'IMG_0001.HEIC', { type: 'image/heic' })],
    })
    input.dispatchEvent(new Event('change', { bubbles: true }))
    await flushPromises()

    const dialog = document.body.querySelector('dialog[open]')!.textContent
    expect(dialog).toContain('IMG_0001.HEIC')
    expect(dialog).toContain('export')
    expect(dialog).toContain('JPEG')
    expect(sent('/media').filter((one) => one.method === 'POST')).toEqual([])
  })

  it('writes the sort back into the address', async () => {
    const router = await visit('/photos')
    wrapper!.findComponent(SelectChip).vm.$emit('update:modelValue', 'recent')
    await flushPromises()
    expect(router.currentRoute.value.query.sort).toBe('recent')
    expect(new URL(sent('/media').at(-1)!.url).searchParams.get('sort')).toBe('recent')
  })

  it('drops a deleted item from the grid without reloading it', async () => {
    await visit('/photos')
    buttons('').length
    const tile = document.body.querySelector<HTMLButtonElement>(
      'button[aria-label="Open Wedding, Lubny, 1947"]',
    )!
    tile.click()
    await flushPromises()
    buttons('Delete').at(-1)!.click()
    await flushPromises()
    buttons('Delete for good').at(-1)!.click()
    await flushPromises()
    expect(sent(`/media/${WEDDING}`, 'DELETE')).toHaveLength(1)
    expect(document.body.querySelector('button[aria-label="Open Wedding, Lubny, 1947"]')).toBeNull()
    expect(document.body.textContent).toContain('0 photos and scans')
  })
})

describe('the viewer', () => {
  it('names the links and the portrait that go before it deletes, and deletes once', async () => {
    wrapper = mount(MediaViewer, {
      props: { ids: [WEDDING], index: 0 },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()

    buttons('Delete').at(-1)!.click()
    await flushPromises()
    expect(sent(`/media/${WEDDING}`, 'DELETE')).toHaveLength(0)
    expect(document.body.textContent).toContain(
      'It comes off Mykola Kovalenko and Marriage · 1947.',
    )
    expect(document.body.textContent).toContain("Mykola Kovalenko's portrait is cut from it")

    buttons('Delete for good').at(-1)!.click()
    await flushPromises()
    expect(sent(`/media/${WEDDING}`, 'DELETE')).toHaveLength(1)
    expect(wrapper.emitted('deleted')).toEqual([[WEDDING]])
  })
})

describe('the upload drawer', () => {
  const original = globalThis.XMLHttpRequest
  afterEach(() => {
    globalThis.XMLHttpRequest = original
  })

  it.each(['photo', 'scan', 'document'] as const)(
    'describes what a %s accepts without promising a fixed size',
    async (kind) => {
      wrapper = mount(UploadDrawer, { props: { show: true, kind }, attachTo: document.body })
      await flushPromises()
      const dialog = document.body.querySelector('dialog[open]')!
      const hint = dialog.textContent!
      expect(hint).toContain('JPEG')
      expect(hint.includes('PDF')).toBe(kind !== 'photo')
      expect(/plain .*text/i.test(hint)).toBe(kind === 'document')
      expect(
        dialog.querySelector<HTMLInputElement>('input[type=file]')!.accept.includes('text/plain'),
      ).toBe(kind === 'document')
      expect(hint).not.toMatch(/\d+\s*MB/i)
    },
  )

  it.each(['photo', 'document'] as const)('explains a refused %s and continues', async (kind) => {
    const statuses = [422, 201]
    const forms: FormData[] = []
    class FakeXhr {
      upload = { onprogress: null }
      onload: (() => void) | null = null
      onerror = null
      onabort = null
      status = 0
      responseText = ''
      open() {}
      setRequestHeader() {}
      send(form: FormData) {
        forms.push(form)
        this.status = statuses.shift()!
        this.responseText = JSON.stringify(
          this.status === 201
            ? { items: [mediaRecord()] }
            : { detail: { code: 'file.unsupported_type', message: 'No', params: {} } },
        )
        queueMicrotask(() => this.onload?.())
      }
    }
    globalThis.XMLHttpRequest = FakeXhr as unknown as typeof XMLHttpRequest
    wrapper = mount(UploadDrawer, {
      props: { show: true, kind, target: { person_id: MYKOLA } },
      attachTo: document.body,
    })
    await flushPromises()
    wrapper
      .findComponent(FileDropzone)
      .vm.$emit('update:modelValue', [
        new File(['<html>'], 'letter.png'),
        new File(['jpeg'], 'wedding.jpg'),
      ])
    await flushPromises()
    await flushPromises()

    expect(forms.map((form) => (form.get('file') as File).name)).toEqual([
      'letter.png',
      'wedding.jpg',
    ])
    expect(forms.every((form) => form.get('person_id') === MYKOLA)).toBe(true)
    const refusal = document.body.querySelector('[aria-label="Uploads"]')!.textContent!
    expect(refusal).toContain('Not a file the archive takes')
    expect(/plain .*text/i.test(refusal)).toBe(kind === 'document')
    expect(wrapper.emitted('uploaded')).toHaveLength(1)
    expect(document.body.textContent).toContain('1 stored')
    for (const label of ['Stored', 'Refused']) {
      const status = document.querySelector(`[aria-label="${label}"]`)!
      expect.soft(status.closest('[aria-hidden="true"]')).toBeNull()
    }
  })
})

describe('the portrait', () => {
  it("shows the person's square once loaded, the silhouette without one", async () => {
    wrapper = mount(Portrait, { props: { id: MYKOLA, url: '/api/portraits/P1' } })
    await flushPromises()
    expect(wrapper.find('img').attributes('src')).toBe('blob:picture')
    await wrapper.setProps({ url: null })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('svg').exists()).toBe(true)
  })
})

describe('the crop editor', () => {
  it('opens on the saved crop of this photo', async () => {
    const CropEditor = (await import('../../src/components/CropEditor.vue')).default
    wrapper = mount(CropEditor, {
      props: {
        show: false,
        media: mediaRecord(),
        person: { id: MYKOLA, name: 'Mykola Kovalenko' },
        start: { x: 0.35, y: 0.275, w: 0.125, h: 0.1875 },
      },
      attachTo: document.body,
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
    const box = document.body.querySelector<HTMLElement>('.fam-crop__box')!
    // 300 x 300 px of 2400 x 1600: 12.5 % across, 18.75 % down, from 35 % / 27.5 %.
    expect(Number.parseFloat(box.style.left)).toBeCloseTo(35, 6)
    expect(Number.parseFloat(box.style.top)).toBeCloseTo(27.5, 6)
    expect(Number.parseFloat(box.style.width)).toBeCloseTo(12.5, 6)
  })
})

describe('after the review', () => {
  const original = globalThis.XMLHttpRequest
  afterEach(() => {
    globalThis.XMLHttpRequest = original
  })

  // An XMLHttpRequest that answers only when the test says so.
  function heldXhr() {
    const sent: { form: FormData; finish: () => void }[] = []
    class FakeXhr {
      upload = { onprogress: null }
      onload: (() => void) | null = null
      onerror = null
      onabort = null
      status = 0
      responseText = ''
      open() {}
      setRequestHeader() {}
      send(form: FormData) {
        sent.push({
          form,
          finish: () => {
            this.status = 201
            this.responseText = JSON.stringify({ items: [mediaRecord()] })
            this.onload?.()
          },
        })
      }
    }
    globalThis.XMLHttpRequest = FakeXhr as unknown as typeof XMLHttpRequest
    return sent
  }

  it('links every picked file to the target it was picked for, whatever the page moves to', async () => {
    const sent = heldXhr()
    wrapper = mount(UploadDrawer, {
      props: { show: true, target: { person_id: 'A' } },
      attachTo: document.body,
    })
    await flushPromises()
    wrapper
      .findComponent(FileDropzone)
      .vm.$emit('update:modelValue', [
        new File(['1'], 'a1.jpg'),
        new File(['2'], 'a2.jpg'),
        new File(['3'], 'a3.jpg'),
      ])
    await flushPromises()
    await wrapper.setProps({ target: { person_id: 'B' } })
    for (let index = 0; index < 3; index += 1) {
      sent[index]!.finish()
      await flushPromises()
    }
    expect(sent.map((item) => item.form.get('person_id'))).toEqual(['A', 'A', 'A'])
  })

  it('refreshes its owner for a file that lands after the drawer closed', async () => {
    const sent = heldXhr()
    wrapper = mount(MediaStrip, {
      props: { media: [], target: { source_id: 'S1' }, of: 'S1' },
      attachTo: document.body,
    })
    buttons('Add scans')[0]!.click()
    await flushPromises()
    expect(document.querySelector('dialog[open]')!.textContent).toContain('Of S1')
    wrapper.findComponent(FileDropzone).vm.$emit('update:modelValue', [new File(['1'], 'p.jpg')])
    await flushPromises()
    wrapper.findComponent(UploadDrawer).vm.$emit('update:show', false)
    await flushPromises()
    expect(wrapper.emitted('changed')).toBeUndefined()
    sent[0]!.finish()
    await flushPromises()
    expect(wrapper.emitted('changed')).toHaveLength(1)
  })

  it('counts a delete once when the next page brings the new total', async () => {
    const other = (id: string, title: string) => mediaRecord({ id, title })
    answers['GET /media'] = (request) =>
      new URL(request.url).searchParams.get('cursor')
        ? { items: [other('M3', 'Third')], total: 2, has_more: false, next_cursor: null }
        : {
            items: [mediaRecord(), other('M2', 'Second')],
            total: 3,
            has_more: true,
            next_cursor: 'next',
          }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/photos', component: PhotosView }],
    })
    await router.push('/photos')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    expect(document.body.textContent).toContain('3 photos and scans')
    document.body
      .querySelector<HTMLButtonElement>('button[aria-label="Open Wedding, Lubny, 1947"]')!
      .click()
    await flushPromises()
    buttons('Delete').at(-1)!.click()
    await flushPromises()
    buttons('Delete for good').at(-1)!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('2 photos and scans')
    buttons('Load more')[0]!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('2 photos and scans')
  })

  it('offers a viewer of the workspace no upload, edit or delete', async () => {
    signInAs('viewer')
    wrapper = mount(MediaViewer, {
      props: { ids: [WEDDING], index: 0, portraitFor: { id: MYKOLA, name: 'Mykola' } },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()
    for (const label of ['Edit', 'Link to…', 'Delete', 'Change portrait', 'Remove portrait']) {
      expect(buttons(label)).toHaveLength(0)
    }
    expect(document.body.querySelector('[aria-label^="Unlink"]')).toBeNull()
    wrapper.unmount()
    const strip = mount(MediaStrip, {
      props: { media: [], target: { source_id: 'S1' }, of: 'S1' },
      attachTo: document.body,
    })
    expect(buttons('Add scans')).toHaveLength(0)
    strip.unmount()
    wrapper = null
  })

  it('offers a viewer of the workspace only Download on a document', async () => {
    signInAs('viewer')
    answers[`GET /media/${WEDDING}`] = () =>
      mediaRecord({
        kind: 'document',
        content_type: 'application/pdf',
        file_name: 'letter.pdf',
        preview_url: null,
        thumbnail_url: null,
        width: null,
        height: null,
      })
    wrapper = mount(MediaViewer, {
      props: { ids: [WEDDING], index: 0 },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()
    expect(document.body.textContent).toContain('PDF')
    expect(viewerActions()).toEqual(['Download'])
  })

  it('keeps Download in the action bar for a viewer of the workspace on a photo', async () => {
    signInAs('viewer')
    wrapper = mount(MediaViewer, {
      props: { ids: [WEDDING], index: 0 },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()
    expect(viewerActions()).toEqual(['Download'])
  })

  it('steps with the arrow keys while the picture has focus at its fitted size', async () => {
    wrapper = mount(MediaViewer, {
      props: { ids: [WEDDING, 'M2'], index: 0 },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    await flushPromises()
    const frame = document.body.querySelector<HTMLElement>('dialog[open] [tabindex="0"]')!
    frame.focus()
    frame.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    expect(wrapper.emitted('update:index')).toEqual([[1]])
  })

  const mykolaWithout = { id: MYKOLA, display_name: 'Mykola Kovalenko', media: [], portrait: null }

  async function galleryAt(address: string) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/photos', component: PhotosView }],
    })
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  it('refreshes the person page for a file that lands after the drawer closed', async () => {
    const sent = heldXhr()
    wrapper = mount(PersonPhotos, {
      props: { person: mykolaWithout },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    document.body.querySelector<HTMLButtonElement>('button[aria-label="Add photos"]')!.click()
    await flushPromises()
    wrapper.findComponent(FileDropzone).vm.$emit('update:modelValue', [new File(['1'], 'p.jpg')])
    await flushPromises()
    wrapper.findComponent(UploadDrawer).vm.$emit('update:show', false)
    await flushPromises()
    expect(wrapper.emitted('changed')).toBeUndefined()
    sent[0]!.finish()
    await flushPromises()
    expect(wrapper.emitted('changed')).toHaveLength(1)
  })

  it('reloads the gallery for a file that lands after the drawer closed', async () => {
    const sent = heldXhr()
    await galleryAt('/photos')
    buttons('Upload')[0]!.click()
    await flushPromises()
    wrapper!.findComponent(FileDropzone).vm.$emit('update:modelValue', [new File(['1'], 'p.jpg')])
    await flushPromises()
    wrapper!.findComponent(UploadDrawer).vm.$emit('update:show', false)
    await flushPromises()
    const before = sent_('/media')
    sent[0]!.finish()
    await flushPromises()
    expect(sent_('/media')).toBe(before + 1)
  })

  it('offers a viewer no Upload in the gallery and no Add on a person', async () => {
    signInAs('viewer')
    await galleryAt('/photos')
    expect(buttons('Upload')).toHaveLength(0)
    wrapper!.unmount()
    // The empty gallery too: its empty state offers no Upload either.
    answers['GET /media'] = () => page([])
    await galleryAt('/photos')
    expect(document.body.textContent).toContain('No photos yet')
    expect(buttons('Upload')).toHaveLength(0)
    wrapper!.unmount()
    wrapper = mount(PersonPhotos, {
      props: { person: mykolaWithout },
      attachTo: document.body,
      global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
    // No button at all: neither the header's Add nor the empty card's "No photos yet · Add".
    expect(document.body.querySelectorAll('.fam-photos__none')).toHaveLength(1)
    expect(
      [...document.body.querySelectorAll('button')].filter(
        (button) => !button.closest('dialog:not([open])'),
      ),
    ).toHaveLength(0)
  })
})

describe('the edit and link popups', () => {
  /** An answer that waits until the test gives it. */
  function held() {
    let give: (value: unknown) => void = () => {}
    const reply = () => new Promise<unknown>((resolve) => (give = resolve))
    return { reply, give: (value: unknown) => give(value) }
  }
  function tryToDismiss() {
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
    )
    pressOutside()
  }

  it('sends the date of an edited photo only when it changed', async () => {
    const dated = mediaRecord({
      date: {
        qualifier: 'exact',
        calendar: 'gregorian',
        start: { year: 12, month: 12, day: null },
        end: null,
        phrase: 'on the back',
        display: 'Dec 12',
      },
    })
    const bodies: Record<string, unknown>[] = []
    for (const change of [
      { label: 'Title', to: 'Wedding' },
      { label: 'Date', to: '1947' },
      { label: 'Date', to: '' },
    ]) {
      mocks.fetcher.mockClear()
      wrapper = mount(MediaEditDrawer, {
        attachTo: document.body,
        props: { show: false, media: dated },
      })
      await wrapper.setProps({ show: true })
      await flushPromises()
      const input = document.body.querySelector<HTMLInputElement>(
        `dialog[open] input[aria-label="${change.label}"]`,
      )!
      input.value = change.to
      input.dispatchEvent(new Event('input'))
      await flushPromises()
      buttons('Save')[0]!.click()
      await flushPromises()
      const [sent] = requests(mocks.fetcher.mock.calls).filter((item) => item.method === 'PATCH')
      bodies.push(await sent!.json())
      wrapper.unmount()
      document.body.innerHTML = ''
    }
    expect(bodies[0]).toMatchObject({ title: 'Wedding' })
    expect(bodies[0]).not.toHaveProperty('date')
    expect(bodies[1]).toMatchObject({ date: { text: '1947' } })
    expect(bodies[2]).toMatchObject({ date: null })
  })

  it('cannot be dismissed while an edit saves', async () => {
    const save = held()
    answers[`PATCH /media/${WEDDING}`] = save.reply
    wrapper = mount(MediaEditDrawer, {
      attachTo: document.body,
      props: { show: false, media: mediaRecord() },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
    const title = document.body.querySelector<HTMLInputElement>('input[aria-label="Title"]')!
    title.value = 'Wedding, Lubny'
    title.dispatchEvent(new Event('input'))
    await flushPromises()
    buttons('Save')[0]!.click()
    await flushPromises()

    // The dialog's × is out of reach while it saves.
    const close = document.body.querySelector<HTMLButtonElement>('dialog[open] .ik-modal__close')
    expect(close?.disabled).toBe(true)
    tryToDismiss()
    await flushPromises()
    expect(wrapper.emitted('update:show')).toBeUndefined()
    save.give(mediaRecord())
    await flushPromises()
    expect(wrapper.emitted('update:show')).toEqual([[false]])
  })

  it('cannot be dismissed while a link is being added', async () => {
    const link = held()
    answers['GET /people'] = () =>
      page([{ id: MYKOLA, display_name: 'Mykola Kovalenko', lifespan: '1921–1990' }])
    answers[`POST /media/${WEDDING}/links`] = link.reply
    wrapper = mount(MediaLinkDrawer, {
      attachTo: document.body,
      props: { show: false, media: mediaRecord({ links: [] }) },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
    const row = [...document.body.querySelectorAll<HTMLElement>('button, [role="button"]')].find(
      (item) => item.textContent?.includes('Mykola Kovalenko'),
    )
    row!.click()
    await flushPromises()

    expect(sent(`/media/${WEDDING}/links`, 'POST')).toHaveLength(1)
    tryToDismiss()
    await flushPromises()
    expect(wrapper.emitted('update:show')).toBeUndefined()
    link.give(mediaRecord())
    await flushPromises()
    expect(wrapper.emitted('update:show')).toEqual([[false]])
  })
})
