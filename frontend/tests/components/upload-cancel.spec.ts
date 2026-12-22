import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { transport } from '../../src/api/client'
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
  open(_method: string, url: string) {
    this.url = url
  }
  setRequestHeader() {}
  abort() {
    this.onabort()
  }
  send() {
    sent.push(this)
  }
}

describe.each([
  ['a photo', (signal: AbortSignal) => uploadFile(photo(), { kind: 'photo' }, () => {}, signal)],
  ['a missing file', (signal: AbortSignal) => attachMissing(photo(), () => {}, signal)],
])('cancelling the upload of %s', (_what, upload) => {
  beforeEach(() => {
    sent = []
    vi.stubGlobal('XMLHttpRequest', FakeRequest)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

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
