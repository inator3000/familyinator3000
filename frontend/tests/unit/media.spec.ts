import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real client: tokens and the workspace header come from it.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { uploadToken } from '../support/uploadToken'
import { setTokensFromResponse, transport, workspaceStore } from '../../src/api/client'
import {
  boxToSquare,
  deleteConsequences,
  fitSquare,
  initialSquare,
  resizeSquare,
  squareToBox,
  uploadFailureMessage,
  uploadFile,
} from '../../src/lib/media'

describe('the portrait square', () => {
  const W = 2400
  const H = 1600

  it('starts centred and inside, on the shorter side', () => {
    const square = initialSquare(W, H)
    expect(square.side).toBe(1280)
    expect(square.x + square.side).toBeLessThanOrEqual(W)
    expect(square.y + square.side).toBeLessThanOrEqual(H)
    expect(square.x).toBe((W - 1280) / 2)
  })

  it('stays inside the photo with its size when dragged past an edge', () => {
    expect(fitSquare({ x: 2300, y: -50, side: 300 }, W, H)).toEqual({ x: 2100, y: 0, side: 300 })
    expect(fitSquare({ x: -10, y: 1500, side: 300 }, W, H)).toEqual({ x: 0, y: 1300, side: 300 })
  })

  it('never grows past the shorter side nor shrinks to nothing', () => {
    expect(fitSquare({ x: 0, y: 0, side: 5000 }, W, H).side).toBe(H)
    expect(fitSquare({ x: 10, y: 10, side: 2 }, W, H).side).toBe(24)
    // Grown at the bottom right corner, it moves in to stay inside.
    expect(resizeSquare({ x: 2000, y: 1200, side: 300 }, 200, W, H)).toEqual({
      x: 1900,
      y: 1100,
      side: 500,
    })
  })

  it('is a square in pixels in the crop the API takes, and comes back the same', () => {
    const square = { x: 830, y: 440, side: 300 }
    const box = squareToBox(square, W, H)
    expect(box.w * W).toBeCloseTo(box.h * H, 6)
    expect(box.x + box.w).toBeLessThanOrEqual(1)
    expect(box.y + box.h).toBeLessThanOrEqual(1)
    expect(boxToSquare(box, W, H)).toEqual(square)
  })
})

describe('deleting a media item', () => {
  it('names every link that goes and whose portrait goes with it', () => {
    const text = deleteConsequences({
      title: 'Wedding, Lubny, 1947',
      links: [
        { target: { kind: 'person', id: 'M', label: 'Mykola Kovalenko' } },
        { target: { kind: 'person', id: 'H', label: 'Hanna Kovalenko' } },
        { target: { kind: 'event', id: 'E', label: 'Marriage · 1947' } },
      ],
      portraits: ['M'],
    })
    expect(text).toContain('It comes off Mykola Kovalenko, Hanna Kovalenko and Marriage · 1947.')
    expect(text).toContain("Mykola Kovalenko's portrait is cut from it and goes too.")
  })

  it('says so when nothing is linked', () => {
    const text = deleteConsequences({ title: 'x', links: [], portraits: [] })
    expect(text).toContain('not linked to anyone')
    expect(text).not.toContain('portrait')
  })
})

describe('upload answers in words', () => {
  it('includes plain text in the alternatives for a refused document, not a scan', () => {
    const refused = { status: 422, code: 'file.unsupported_type', message: '' }
    expect(uploadFailureMessage(refused, 'document')).toMatch(/plain .*text/i)
    expect(uploadFailureMessage(refused, 'scan')).not.toMatch(/plain .*text/i)
  })

  it("says why a file was refused, the proxy's bare 413 too", () => {
    expect(
      uploadFailureMessage({ status: 422, code: 'file.unsupported_type', message: 'x' }),
    ).toMatch(/JPEG, PNG/)
    expect(uploadFailureMessage({ status: 413, code: '', message: '' })).toMatch(/Larger/)
    expect(
      uploadFailureMessage({ status: 507, code: 'insufficient_storage', message: '' }),
    ).toMatch(/disk is full/)
    expect(uploadFailureMessage({ status: 0, code: '', message: '' })).toMatch(/reach/)
  })
})

// A scripted XMLHttpRequest: each send answers with the next status.
class FakeXhr {
  static answers: { status: number; body: unknown }[] = []
  static sent: { headers: Record<string, string>; form: FormData }[] = []
  headers: Record<string, string> = {}
  upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null }
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  onabort: (() => void) | null = null
  status = 0
  responseText = ''
  open() {}
  abort() {
    this.onabort?.()
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value
  }
  send(form: FormData) {
    FakeXhr.sent.push({ headers: { ...this.headers }, form })
    const answer = FakeXhr.answers.shift()!
    queueMicrotask(() => {
      this.upload.onprogress?.({ lengthComputable: true, loaded: 5, total: 10 } as ProgressEvent)
      this.status = answer.status
      this.responseText = JSON.stringify(answer.body)
      this.onload?.()
    })
  }
}

describe('uploadFile', () => {
  const original = globalThis.XMLHttpRequest
  const oldToken = uploadToken()
  const newToken = uploadToken('session-one', 'member', 2)
  beforeEach(() => {
    FakeXhr.answers = []
    FakeXhr.sent = []
    vi.spyOn(workspaceStore, 'getActiveWorkspaceId').mockReturnValue('desk')
    globalThis.XMLHttpRequest = FakeXhr as unknown as typeof XMLHttpRequest
    setTokensFromResponse({ access_token: oldToken })
  })
  afterEach(() => {
    globalThis.XMLHttpRequest = original
    vi.restoreAllMocks()
  })

  it('sends the kind, the target and the file with the bearer token, and reports progress', async () => {
    FakeXhr.answers.push({ status: 201, body: { items: [{ id: 'm1', title: 'scan' }] } })
    const progress: number[] = []
    const file = new File(['%PDF-'], 'page.pdf')
    const media = await uploadFile(
      file,
      { kind: 'scan', target: { source_id: 'S1' } },
      (fraction) => progress.push(fraction),
    )
    expect(media.id).toBe('m1')
    expect(progress).toEqual([0.5])
    const { headers, form } = FakeXhr.sent[0]!
    expect(headers.Authorization).toBe(`Bearer ${oldToken}`)
    expect(form.get('kind')).toBe('scan')
    expect(form.get('source_id')).toBe('S1')
    expect((form.get('file') as File).name).toBe('page.pdf')
  })

  it('refreshes an expired session once and sends again', async () => {
    FakeXhr.answers.push(
      { status: 401, body: { detail: 'expired' } },
      { status: 201, body: { items: [{ id: 'm2' }] } },
    )
    vi.spyOn(transport, 'refreshTokens').mockImplementation(async () => {
      setTokensFromResponse({ access_token: newToken })
      return true
    })
    const media = await uploadFile(new File(['x'], 'a.jpg'), { kind: 'photo' })
    expect(media.id).toBe('m2')
    expect(FakeXhr.sent.map((item) => item.headers.Authorization)).toEqual([
      `Bearer ${oldToken}`,
      `Bearer ${newToken}`,
    ])
  })

  it("rejects with the server's code for a refused file", async () => {
    FakeXhr.answers.push({
      status: 422,
      body: { detail: { code: 'file.unsupported_type', message: 'No', params: {} } },
    })
    await expect(uploadFile(new File(['<html>'], 'a.png'), { kind: 'photo' })).rejects.toEqual({
      status: 422,
      code: 'file.unsupported_type',
      message: 'No',
    })
    expect(mocks.fetcher).not.toHaveBeenCalled()
  })
})
