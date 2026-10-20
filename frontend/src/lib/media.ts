import { onScopeDispose, ref, watch, type Ref } from 'vue'
import { api, transport, workspaceStore } from '../api/client'
import type { Box, MediaKind, MediaRecord, MediaUploaded } from '../api/contracts'

// Images answer only with the API's credentials, which an <img src> cannot
// send: each is fetched once as a blob and shown through an object URL. A
// file never changes under its URL (a new portrait is a new URL), so the URL
// is the cache key; the oldest entries are released past the limit.
const MAX_CACHED = 400
const cache = new Map<string, Promise<string>>()

function release(url: string) {
  const entry = cache.get(url)
  cache.delete(url)
  void entry?.then((objectUrl) => URL.revokeObjectURL(objectUrl)).catch(() => {})
}

function objectUrlFor(url: string): Promise<string> {
  const cached = cache.get(url)
  if (cached) {
    // Most recently used goes last.
    cache.delete(url)
    cache.set(url, cached)
    return cached
  }
  const loading = api.fileBlob(url).then((blob) => URL.createObjectURL(blob))
  cache.set(url, loading)
  loading.catch(() => cache.delete(url))
  while (cache.size > MAX_CACHED) {
    const oldest = cache.keys().next().value
    if (oldest === undefined) break
    release(oldest)
  }
  return loading
}

/** Forget every cached image (sign-out, another workspace). */
export function clearImageCache() {
  for (const url of [...cache.keys()]) release(url)
}

/** An object URL for an authenticated image URL, or '' until it has loaded. */
export function useAuthedImage(url: Ref<string | null | undefined>): Ref<string> {
  const src = ref('')
  let current = 0
  watch(
    url,
    (next) => {
      const ticket = ++current
      src.value = ''
      if (!next) return
      objectUrlFor(next).then(
        (objectUrl) => {
          if (ticket === current) src.value = objectUrl
        },
        () => {},
      )
    },
    { immediate: true },
  )
  onScopeDispose(() => {
    current += 1
  })
  return src
}

/**
 * An object URL for one large file (a scan's original), owned by the caller's
 * scope instead of the cache: released as soon as the URL changes or the
 * scope ends, so paging through originals never piles them up in the tab.
 */
export function useOwnedObjectUrl(url: Ref<string | null | undefined>): Ref<string> {
  const src = ref('')
  let current = 0
  const releaseCurrent = () => {
    if (src.value) URL.revokeObjectURL(src.value)
    src.value = ''
  }
  watch(
    url,
    (next) => {
      const ticket = ++current
      releaseCurrent()
      if (!next) return
      api.fileBlob(next).then(
        (blob) => {
          if (ticket === current) src.value = URL.createObjectURL(blob)
        },
        () => {},
      )
    },
    { immediate: true },
  )
  onScopeDispose(() => {
    current += 1
    releaseCurrent()
  })
  return src
}

/** What a tile needs of a media item (a summary, a target's ref, a record). */
export interface MediaTileItem {
  id: string
  title: string
  thumbnail_url: string | null
  preview_url: string | null
  content_type: string
}

// -- uploads ---------------------------------------------------------------------

/** Images the server takes; HEIC phones convert to JPEG when they upload. */
const IMAGE_ACCEPT = 'image/jpeg,image/png,image/webp,image/avif'
export const ACCEPT: Record<MediaKind, string> = {
  photo: IMAGE_ACCEPT,
  scan: `${IMAGE_ACCEPT},application/pdf`,
  document: `${IMAGE_ACCEPT},application/pdf,text/plain`,
}
export const KIND_LABELS: Record<MediaKind, string> = {
  photo: 'Photo',
  scan: 'Scan',
  document: 'Document',
}

export interface UploadTarget {
  person_id?: string
  event_id?: string
  source_id?: string
  family_id?: string
}

export interface UploadFailure {
  status: number
  code: string
  message: string
}

const FAILURES: Record<string, string> = {
  'file.unsupported_type': 'Not a file the archive takes (JPEG, PNG, WebP, AVIF or PDF)',
  'file.too_large': 'Larger than the archive takes',
  'file.too_many': 'Too many files at once',
  'media.limit_reached': 'The archive holds as many photos as it may',
  insufficient_storage: "The server's disk is full; nothing was stored",
}

/** What a failed upload says to the person who sent it. */
export function uploadFailureMessage(failure: UploadFailure): string {
  if (FAILURES[failure.code]) return FAILURES[failure.code]!
  if (failure.status === 413) return FAILURES['file.too_large']!
  if (failure.status === 0) return 'Could not reach the server'
  if (failure.status >= 500) return 'The server could not store it; try again'
  return failure.message || 'Could not be uploaded'
}

function failureOf(status: number, text: string): UploadFailure {
  let detail: { code?: string; message?: string } | undefined
  try {
    const body = JSON.parse(text) as { detail?: unknown }
    if (body.detail && typeof body.detail === 'object' && !Array.isArray(body.detail)) {
      detail = body.detail as { code?: string; message?: string }
    }
  } catch {
    detail = undefined
  }
  return { status, code: detail?.code ?? '', message: detail?.message ?? '' }
}

function send(
  form: FormData,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<{ status: number; text: string }> {
  // The kit's transport is fetch, which reports no upload progress: one
  // XMLHttpRequest with the same bearer token and workspace header.
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/media')
    const token = transport.getAccessToken()
    if (token) request.setRequestHeader('Authorization', `Bearer ${token}`)
    const workspace = workspaceStore.getActiveWorkspaceId()
    if (workspace) request.setRequestHeader('X-Workspace-ID', String(workspace))
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total) onProgress(event.loaded / event.total)
    }
    request.onload = () => resolve({ status: request.status, text: request.responseText })
    request.onerror = () => resolve({ status: 0, text: '' })
    request.onabort = () => reject(new DOMException('Aborted', 'AbortError'))
    signal?.addEventListener('abort', () => request.abort(), { once: true })
    request.send(form)
  })
}

/**
 * One file to `POST /api/media`, linked to `target` when given; resolves to
 * the stored item, rejects with an `UploadFailure`. A 401 refreshes the
 * session once and sends again.
 */
export async function uploadFile(
  file: File,
  options: { kind: MediaKind; target?: UploadTarget; title?: string },
  onProgress: (fraction: number) => void = () => {},
  signal?: AbortSignal,
): Promise<MediaRecord> {
  const build = () => {
    const form = new FormData()
    form.append('kind', options.kind)
    if (options.title) form.append('title', options.title)
    for (const [key, value] of Object.entries(options.target ?? {})) {
      if (value) form.append(key, value)
    }
    form.append('file', file, file.name)
    return form
  }
  let answer = await send(build(), onProgress, signal)
  if (answer.status === 401 && (await transport.refreshTokens())) {
    answer = await send(build(), onProgress, signal)
  }
  if (answer.status === 201) return (JSON.parse(answer.text) as MediaUploaded).items[0]!
  throw failureOf(answer.status, answer.text)
}

// -- squares ---------------------------------------------------------------------

/** A square crop in fractions of an image `width` x `height`. */
export interface Square {
  x: number
  y: number
  /** The side in pixels of the upright image. */
  side: number
}

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high)

/** The largest centred square, a little inset: where the crop editor starts. */
export function initialSquare(width: number, height: number): Square {
  const side = Math.round(Math.min(width, height) * 0.8)
  return { x: Math.round((width - side) / 2), y: Math.round((height - side) / 2), side }
}

/** Keep a square inside the image and at least `minSide` pixels. */
export function fitSquare(square: Square, width: number, height: number, minSide = 24): Square {
  const side = clamp(
    Math.round(square.side),
    Math.min(minSide, width, height),
    Math.min(width, height),
  )
  return {
    side,
    x: clamp(Math.round(square.x), 0, width - side),
    y: clamp(Math.round(square.y), 0, height - side),
  }
}

/** Resize around the centre (keyboard +/-), kept inside. */
export function resizeSquare(square: Square, delta: number, width: number, height: number): Square {
  const centreX = square.x + square.side / 2
  const centreY = square.y + square.side / 2
  const side = square.side + delta
  return fitSquare({ x: centreX - side / 2, y: centreY - side / 2, side }, width, height)
}

/** The crop the API takes: fractions of the width and the height. */
export function squareToBox(square: Square, width: number, height: number): Box {
  return {
    x: square.x / width,
    y: square.y / height,
    w: Math.min(square.side / width, 1 - square.x / width),
    h: Math.min(square.side / height, 1 - square.y / height),
  }
}

/** A stored crop back in pixels (the editor reopens on the current portrait). */
export function boxToSquare(box: Box, width: number, height: number): Square {
  return fitSquare({ x: box.x * width, y: box.y * height, side: box.w * width }, width, height)
}

// -- the gallery -----------------------------------------------------------------

/** "1940s" filters: the decades the archive's dates can name, newest last. */
export function decadeRange(decade: number): { year_from: number; year_to: number } {
  return { year_from: decade, year_to: decade + 9 }
}

/** What a tile says under the picture: its date, else nothing. */
export function mediaCaption(item: { date: { display: string } | null }): string {
  return item.date?.display ?? ''
}

/** "a, b and c" */
function listWords(words: string[]): string {
  if (words.length <= 1) return words[0] ?? ''
  return `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`
}

/**
 * What deleting a media item takes with it, in words: the links it comes off
 * (the media's own targets stay) and the portraits cut from it.
 */
export function deleteConsequences(media: {
  title: string
  links: { target: { kind: string; id: string; label: string } }[]
  portraits: string[]
}): string {
  const parts = [`The file goes for good.`]
  if (media.links.length) {
    parts.push(`It comes off ${listWords(media.links.map((link) => link.target.label))}.`)
  } else {
    parts.push('It is not linked to anyone or anything.')
  }
  if (media.portraits.length) {
    const names = media.portraits.map(
      (id) =>
        media.links.find((link) => link.target.kind === 'person' && link.target.id === id)?.target
          .label ?? 'someone',
    )
    const whose =
      names.length === 1 ? `${names[0]}'s portrait is` : `The portraits of ${listWords(names)} are`
    parts.push(`${whose} cut from it and go${names.length === 1 ? 'es' : ''} too.`)
  }
  return parts.join(' ')
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value >= 10 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`
}
