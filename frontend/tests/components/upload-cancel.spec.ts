import { clearToasts, FileDropzone, Toaster } from '@inator3000/ui-kit/v2'
import UploadDrawer from '../../src/components/UploadDrawer.vue'
import { uploadToken } from '../support/uploadToken'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { onArchiveReadOnly, transport, workspaceStore } from '../../src/api/client'
import { attachMissing } from '../../src/lib/imports'
import { uploadFile } from '../../src/lib/media'

const photo = () => new File(['x'], 'taras.jpg', { type: 'image/jpeg' })

// What the server receives: every request that is really sent.
let sent: FakeRequest[]
class FakeRequest {
  status = 0
  responseText = ''
  upload = {}
  onload = () => {}
  onerror = () => {}
  onabort = () => {}
  url = ''
  headers: Record<string, string> = {}
  open(_method: string, url: string) {
    this.url = url
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value
  }
  abort() {
    this.onabort()
  }
  send() {
    sent.push(this)
  }
}

const UPLOADS = [
  ['a photo', (signal: AbortSignal) => uploadFile(photo(), { kind: 'photo' }, () => {}, signal)],
  ['a missing file', (signal: AbortSignal) => attachMissing(photo(), () => {}, signal)],
] as const

beforeEach(() => {
  sent = []
  vi.stubGlobal('XMLHttpRequest', FakeRequest)
  vi.spyOn(workspaceStore, 'getActiveWorkspaceId').mockReturnValue('desk')
  vi.spyOn(transport, 'getAccessToken').mockReturnValue(uploadToken())
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('the destination picked for an upload', () => {
  let drawer: ReturnType<typeof mount>
  let toaster: ReturnType<typeof mount>
  beforeEach(async () => {
    toaster = mount(Toaster, { attachTo: document.body })
    drawer = mount(UploadDrawer, { attachTo: document.body, props: { show: true } })
    await flushPromises()
  })
  afterEach(() => {
    if (drawer.exists()) drawer.unmount()
    toaster.unmount()
    clearToasts()
  })

  function answer(status: number) {
    sent[0]!.status = status
    sent[0]!.responseText = JSON.stringify({ items: [{ id: 'one' }] })
    sent[0]!.onload()
  }

  it.each([
    ['archive', () => vi.mocked(workspaceStore.getActiveWorkspaceId).mockReturnValue('club')],
    ['session', () => vi.mocked(transport.getAccessToken).mockReturnValue(uploadToken('other'))],
    [
      'account',
      () =>
        vi.mocked(transport.getAccessToken).mockReturnValue(uploadToken('session-one', 'other')),
    ],
  ] as const)('does not send queued files after a change of %s', async (_, change) => {
    drawer.findComponent(FileDropzone).vm.$emit('update:modelValue', [photo(), photo(), photo()])
    await flushPromises()
    expect(sent.map((request) => request.headers['X-Workspace-ID'])).toEqual(['desk'])
    await drawer.setProps({ show: false })
    drawer.unmount()
    change()
    answer(201)
    await flushPromises()
    expect(sent).toHaveLength(1)
    expect(document.body.textContent).toContain('Upload stopped')
  })

  it.each(['archive', 'session'])('does not start without an identifiable %s', async (what) => {
    if (what === 'archive') vi.mocked(workspaceStore.getActiveWorkspaceId).mockReturnValue(null)
    else vi.mocked(transport.getAccessToken).mockReturnValue('unknown')
    drawer.findComponent(FileDropzone).vm.$emit('update:modelValue', [photo()])
    await flushPromises()
    expect(sent).toHaveLength(0)
    expect(document.body.textContent).toContain('Upload stopped')
  })

  it('does not report a stored photo to the newly open archive', async () => {
    drawer.findComponent(FileDropzone).vm.$emit('update:modelValue', [photo()])
    await flushPromises()
    vi.mocked(workspaceStore.getActiveWorkspaceId).mockReturnValue('club')
    answer(201)
    await flushPromises()
    expect(drawer.emitted('uploaded')).toBeUndefined()
  })

  it.each(['archive', 'session'])(
    'does not retry if the %s changes during refresh',
    async (what) => {
      const refresh = Promise.withResolvers<boolean>()
      vi.spyOn(transport, 'refreshTokens').mockReturnValue(refresh.promise)
      drawer.findComponent(FileDropzone).vm.$emit('update:modelValue', [photo(), photo()])
      await flushPromises()
      answer(401)
      await flushPromises()
      expect(transport.refreshTokens).toHaveBeenCalledOnce()
      if (what === 'archive') vi.mocked(workspaceStore.getActiveWorkspaceId).mockReturnValue('club')
      else vi.mocked(transport.getAccessToken).mockReturnValue(uploadToken('other'))
      refresh.resolve(true)
      await flushPromises()
      expect(sent).toHaveLength(1)
      expect(document.body.textContent).toContain('Upload stopped')
    },
  )

  it('does not refresh a replacement session for a stale 401', async () => {
    vi.spyOn(transport, 'refreshTokens').mockResolvedValue(true)
    drawer.findComponent(FileDropzone).vm.$emit('update:modelValue', [photo()])
    await flushPromises()
    vi.mocked(transport.getAccessToken).mockReturnValue(uploadToken('other'))
    answer(401)
    await flushPromises()
    expect(transport.refreshTokens).not.toHaveBeenCalled()
    expect(sent).toHaveLength(1)
    expect(document.body.textContent).toContain('Upload stopped')
  })
})

// A member of several archives: without it the file would go to their default one.
it.each(UPLOADS)('the upload of %s names the archive that is open', (_what, upload) => {
  vi.spyOn(workspaceStore, 'getActiveWorkspaceId').mockReturnValue('archive-2')
  void upload(new AbortController().signal).catch(() => {})
  expect(sent.map((request) => request.headers['X-Workspace-ID'])).toEqual(['archive-2'])
})

// The import that refused it runs in the archive the file was sent to, not in the one
// switched to meanwhile.
it.each([
  ['is said', 'archive-1', 1],
  ['is not said of the archive switched to meanwhile', 'archive-2', 0],
] as const)('that an import refused an upload %s', async (_what, openThen, times) => {
  const said = vi.fn()
  onArchiveReadOnly(said)
  const open = vi.spyOn(workspaceStore, 'getActiveWorkspaceId').mockReturnValue('archive-1')
  for (const [, upload] of UPLOADS) {
    said.mockClear()
    sent = []
    open.mockReturnValue('archive-1')
    const outcome = upload(new AbortController().signal).catch((error: unknown) => error)
    open.mockReturnValue(openThen)
    sent[0]!.status = 409
    sent[0]!.responseText = JSON.stringify({ detail: { code: 'import.in_progress', message: '' } })
    sent[0]!.onload()
    expect(await outcome).toMatchObject({ status: 409, code: 'import.in_progress' })
    expect(said).toHaveBeenCalledTimes(times)
  }
  onArchiveReadOnly(null)
})

describe.each(UPLOADS)('cancelling the upload of %s', (_what, upload) => {
  it('sends nothing more when it falls while the session is refreshed', async () => {
    let refreshed = (_ok: boolean) => {}
    vi.spyOn(transport, 'refreshTokens').mockImplementation(
      () => new Promise<never>((resolve) => (refreshed = resolve as never)),
    )
    const cancel = new AbortController()
    const outcome = upload(cancel.signal).catch((error: unknown) => error)
    sent[0]!.status = 401
    sent[0]!.onload()
    await flushPromises()

    cancel.abort()
    refreshed(true)

    expect(await outcome).toMatchObject({ name: 'AbortError' })
    expect(sent).toHaveLength(1)
  })

  it('sends nothing at all when it was cancelled before it started', async () => {
    const outcome = await upload(AbortSignal.abort()).catch((error: unknown) => error)
    expect(outcome).toMatchObject({ name: 'AbortError' })
    expect(sent).toHaveLength(0)
  })
})
