import { flushPromises } from '@vue/test-utils'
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
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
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
