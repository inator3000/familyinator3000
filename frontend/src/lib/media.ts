import { PHOTO_ACCEPT } from '@inator3000/ui-kit/v2'
import { archiveFoundReadOnly, images, transport, workspaceStore } from '../api/client'
import type { Box, MediaKind, MediaRecord, MediaUploaded } from '../api/contracts'

// Images answer only with the API's credentials, which an <img src> cannot
// send: they load through the API context's images on the app's transport
// (cached thumbnails, one original at a time), cleared with the credentials.
// The same images are the kit's default for AccountAvatar and WorkspaceAvatar,
// and a picture link on another site (avatar_url) shows as it is.
export { images }

/** What a tile needs of a media item (a summary, a target's ref, a record). */
export interface MediaTileItem {
  id: string
  title: string
  thumbnail_url: string | null
  preview_url: string | null
  content_type: string
}

// -- uploads ---------------------------------------------------------------------

export const ACCEPT: Record<MediaKind, string> = {
  photo: PHOTO_ACCEPT,
  scan: `${PHOTO_ACCEPT},application/pdf`,
  document: `${PHOTO_ACCEPT},application/pdf,text/plain`,
}
export const FORMATS: Record<MediaKind, string> = {
  photo: 'JPEG, PNG, WebP or AVIF',
  scan: 'JPEG, PNG, WebP, AVIF or PDF',
  document: 'JPEG, PNG, WebP, AVIF, PDF or plain UTF-8 text',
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
  'file.too_large': 'Larger than the archive takes',
  'file.too_many': 'Too many files at once',
  'media.limit_reached': 'The archive holds as many photos as it may',
  insufficient_storage: "The server's disk is full; nothing was stored",
}

/** What a failed upload says to the person who sent it. */
export function uploadFailureMessage(failure: UploadFailure, kind: MediaKind = 'photo'): string {
  if (failure.code === 'file.unsupported_type') {
    return `Not a file the archive takes (${FORMATS[kind]})`
  }
  if (FAILURES[failure.code]) return FAILURES[failure.code]!
  if (failure.status === 413) return FAILURES['file.too_large']!
  if (failure.status === 0) return 'Could not reach the server'
  if (failure.status >= 500) return 'The server could not store it; try again'
  return failure.message || 'Could not be uploaded'
}

// Browser access tokens rotate on refresh. Compare the stable member and
// session claims only for continuity; the server still authenticates the token.
function sessionKey(token: string | null) {
  const payload = token?.split('.')[1]
  if (!payload) return null
  try {
    const { sub, sid } = JSON.parse(atob(payload.replace(/-/g, '+').replace(/_/g, '/')))
    if (typeof sub === 'string' && sub && typeof sid === 'string' && sid) {
      return JSON.stringify([sub, sid])
    }
  } catch {
    // Without both identifiers a refresh cannot be distinguished from a new login.
  }
  return null
}

export function uploadDestination() {
  return {
    archive: workspaceStore.getActiveWorkspaceId(),
    session: sessionKey(transport.getAccessToken()),
  }
}
type UploadDestination = ReturnType<typeof uploadDestination>

export function stillAtDestination(picked: UploadDestination, current = uploadDestination()) {
  return (
    !!picked.archive &&
    !!picked.session &&
    picked.archive === current.archive &&
    picked.session === current.session
  )
}

export class UploadDestinationChanged extends Error {
  constructor() {
    super('Upload stopped. Check your archive and sign-in, then choose the remaining files again.')
  }
}

/** What `send` came back with; `archive` is the one it was sent for. */
export interface Answer {
  status: number
  text: string
  archive: ReturnType<typeof workspaceStore.getActiveWorkspaceId>
}

export function failureOf({ status, text, archive }: Answer): UploadFailure {
  let detail: { code?: string; message?: string } | undefined
  try {
    const body = JSON.parse(text) as { detail?: unknown }
    if (body.detail && typeof body.detail === 'object' && !Array.isArray(body.detail)) {
      detail = body.detail as { code?: string; message?: string }
    }
  } catch {
    detail = undefined
  }
  if (detail?.code === 'import.in_progress') archiveFoundReadOnly(archive)
  return { status, code: detail?.code ?? '', message: detail?.message ?? '' }
}

/**
 * One POST with upload progress. The kit's transport is fetch, which reports
 * none: an XMLHttpRequest with the same bearer token and workspace header.
 */
export function send(
  form: FormData | Blob,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
  url = '/api/media',
  contentType?: string,
  destination?: UploadDestination,
): Promise<Answer> {
  return new Promise((resolve, reject) => {
    // Cancelled before this request, for instance while the session was refreshed.
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'))
      return
    }
    const request = new XMLHttpRequest()
    request.open('POST', url)
    if (contentType) request.setRequestHeader('Content-Type', contentType)
    const token = transport.getAccessToken()
    const archive = workspaceStore.getActiveWorkspaceId()
    if (destination && !stillAtDestination(destination, { archive, session: sessionKey(token) })) {
      throw new UploadDestinationChanged()
    }
    if (token) request.setRequestHeader('Authorization', `Bearer ${token}`)
    if (archive) request.setRequestHeader('X-Workspace-ID', String(archive))
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total) onProgress(event.loaded / event.total)
    }
    request.onload = () => resolve({ status: request.status, text: request.responseText, archive })
    request.onerror = () => resolve({ status: 0, text: '', archive })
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
  options: { kind: MediaKind; target?: UploadTarget; placeId?: string | null; title?: string },
  onProgress: (fraction: number) => void = () => {},
  signal?: AbortSignal,
  destination = uploadDestination(),
): Promise<MediaRecord> {
  const build = () => {
    const form = new FormData()
    form.append('kind', options.kind)
    if (options.title) form.append('title', options.title)
    if (options.placeId) form.append('place_id', options.placeId)
    for (const [key, value] of Object.entries(options.target ?? {})) {
      if (value) form.append(key, value)
    }
    form.append('file', file, file.name)
    return form
  }
  const post = () => send(build(), onProgress, signal, '/api/media', undefined, destination)
  let answer = await post()
  if (answer.status === 401) {
    if (!stillAtDestination(destination)) throw new UploadDestinationChanged()
    if (await transport.refreshTokens()) answer = await post()
  }
  if (answer.status === 201) return (JSON.parse(answer.text) as MediaUploaded).items[0]!
  throw failureOf(answer)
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
