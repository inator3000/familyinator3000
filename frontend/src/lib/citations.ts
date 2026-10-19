import { isApiError } from '@inator/ui-kit/api'
import type { components } from '../api/generated/openapi'
import { fieldErrors } from './errors'
import {
  type CitationQuality,
  emptySourceDraft,
  qualityLabel,
  type SourceDraft,
  sourceCreatePayload,
} from './sources'

type CitationOut = components['schemas']['CitationOut']
type CitationItemIn = components['schemas']['CitationItemIn']
type SourceRef = components['schemas']['SourceRefOut']

/** The source a citation points at: one of the archive's, or one made with it. */
export type CitedSource = { mode: 'existing'; ref: SourceRef } | { mode: 'new'; draft: SourceDraft }

/** A citation as the editors hold it (`CitationsEditor.vue`'s v-model items). */
export interface CitationDraft {
  /** Local key: stays with the row while the list changes. */
  key: number
  /** The citation's id when the fact already has it. */
  id: string | null
  source: CitedSource
  page: string
  quality: CitationQuality | null
  excerpt: string
  note: string
}

let nextKey = 0

export function newCitationDraft(source: CitedSource): CitationDraft {
  return { key: nextKey++, id: null, source, page: '', quality: null, excerpt: '', note: '' }
}

export function newSourceCitation(): CitationDraft {
  return newCitationDraft({ mode: 'new', draft: emptySourceDraft() })
}

export function citationDrafts(
  citations: readonly CitationOut[] | null | undefined,
): CitationDraft[] {
  return (citations ?? []).map((citation) => ({
    key: nextKey++,
    id: citation.id,
    source: { mode: 'existing', ref: citation.source },
    page: citation.page ?? '',
    quality: citation.quality,
    excerpt: citation.excerpt ?? '',
    note: citation.note ?? '',
  }))
}

function text(value: string): string | null {
  return value.trim() || null
}

/** One citation as the API takes it: `CitationItemIn`, or the fields of `POST /citations`. */
export function citationItem(draft: CitationDraft): CitationItemIn {
  const item: CitationItemIn = {}
  if (draft.id) item.id = draft.id
  if (draft.source.mode === 'existing') item.source_id = draft.source.ref.id
  else item.source = sourceCreatePayload(draft.source.draft)
  item.page = text(draft.page)
  item.quality = draft.quality
  item.excerpt = text(draft.excerpt)
  item.note = text(draft.note)
  return item
}

/** A fact's whole citation list, in order (`citations` of an event or a name). */
export function citationItems(drafts: readonly CitationDraft[]): CitationItemIn[] {
  return drafts.map(citationItem)
}

/** Whether the list differs from what the fact has: only then is it sent. */
export function citationsChanged(
  original: readonly CitationOut[] | null | undefined,
  drafts: readonly CitationDraft[],
): boolean {
  return (
    JSON.stringify(citationItems(citationDrafts(original))) !==
    JSON.stringify(citationItems(drafts))
  )
}

/** What a row shows: the badge, the title and the muted page · quality. */
export function citationSummary(draft: CitationDraft): {
  label: string
  title: string
  meta: string
} {
  const source = draft.source
  const meta = [text(draft.page), qualityLabel(draft.quality)].filter(Boolean).join(' · ')
  if (source.mode === 'existing') return { label: source.ref.label, title: source.ref.title, meta }
  return { label: 'New', title: source.draft.title.trim() || 'New source', meta }
}

/** Where a source is kept, in a results row: call number · archive. */
export function sourceWhere(source: {
  call_number: string | null
  repository: { name: string; short_name: string | null } | null
}): string {
  const archive = source.repository ? source.repository.short_name || source.repository.name : ''
  return [source.call_number, archive].filter(Boolean).join(' · ')
}

// -- problems --------------------------------------------------------------------

/** Messages by draft key, then by path inside the citation (`page`, `source.title`, …; `''`
 * is the row itself — its `id`, its `source_id` or the citation as a whole). */
export type CitationProblems = Record<number, Record<string, string>>

const ROW_PARTS = new Set(['', 'id', 'source_id'])

const CODES: Record<string, string> = {
  'citation.not_on_fact': 'This citation is no longer on the record. Remove it and cite again.',
  'source.not_found': 'This source is no longer in the archive. Remove it and cite another.',
  'repository.not_found': 'That archive is no longer in the list. Choose it again.',
}

/**
 * Every message of a failed save by dotted path (`citations.0.source.title`): a 422's field
 * messages, and the app's 404 / 422 answers that name a `params.path` (a cited source that
 * is gone, a citation the fact does not have).
 */
export function pathProblems(error: unknown): Record<string, string> {
  const found = fieldErrors(error)
  if (!isApiError(error)) return found
  const detail = (error.body as { detail?: unknown } | null)?.detail
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return found
  const { code, message, params } = detail as {
    code?: string
    message?: string
    params?: { path?: string }
  }
  if (!params?.path) return found
  const path = params.path.replace(/\[(\d+)\]/g, '.$1')
  return { ...found, [path]: (code && CODES[code]) || message || found[path] || '' }
}

/**
 * The problems under `prefix` (`citations`, `names.1.citations`, or `''` for a single
 * citation) placed on the drafts that were sent, by their keys.
 */
export function citationProblems(
  found: Record<string, string>,
  prefix: string,
  sent: readonly number[],
): CitationProblems {
  const placed: CitationProblems = {}
  const head = prefix ? `${prefix}.` : ''
  for (const [path, message] of Object.entries(found)) {
    if (!path.startsWith(head)) continue
    const match = /^(\d+)(?:\.(.*))?$/.exec(path.slice(head.length))
    const key = match ? sent[Number(match[1])] : undefined
    if (key === undefined) continue
    const part = ROW_PARTS.has(match![2] ?? '') ? '' : match![2]!
    placed[key] = { ...placed[key], [part]: placed[key]?.[part] || message }
  }
  return placed
}

/** The single-citation form of the same (a `POST /citations` answer: `source.title`, `page`). */
export function singleCitationProblems(
  found: Record<string, string>,
  key: number,
): CitationProblems {
  const own: Record<string, string> = {}
  for (const [path, message] of Object.entries(found))
    own[ROW_PARTS.has(path) ? '' : path] = message
  return Object.keys(own).length ? { [key]: own } : {}
}

/** What the form checks before sending: a new source needs a title, a new archive a name. */
export function draftProblems(drafts: readonly CitationDraft[]): CitationProblems {
  const placed: CitationProblems = {}
  for (const draft of drafts) {
    if (draft.source.mode !== 'new') continue
    const source = draft.source.draft
    const own: Record<string, string> = {}
    if (!source.title.trim()) own['source.title'] = 'Give the source a title'
    if (source.repository.mode === 'new' && !source.repository.name.trim())
      own['source.repository.name'] = 'Name the archive'
    if (Object.keys(own).length) placed[draft.key] = own
  }
  return placed
}

/** The problems of one draft under `source.`, as `SourceFields` takes them. */
export function sourceProblems(
  problems: Record<string, string> | undefined,
): Record<string, string> {
  return Object.fromEntries(
    Object.entries(problems ?? {})
      .filter(([path]) => path.startsWith('source.'))
      .map(([path, message]) => [path.slice('source.'.length), message]),
  )
}

/** Both sets of messages, the first one's winning on the same field. */
export function mergeProblems(first: CitationProblems, second: CitationProblems): CitationProblems {
  const merged: CitationProblems = { ...second }
  for (const [key, own] of Object.entries(first))
    merged[Number(key)] = { ...second[Number(key)], ...own }
  return merged
}
