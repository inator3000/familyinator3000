import { transport } from '../api/client'
import type {
  AttachResult,
  ChildRelation,
  ImportActivity,
  ImportChanges,
  ImportPreview,
  ImportRecord,
  ImportRelationConflict,
  ImportStartInput,
  ImportStatus,
  MissingTarget,
} from '../api/contracts'
import { failureOf, send, type UploadFailure } from './media'
import { count } from './people'
import { countsText } from './places'

export const GEDCOM_ACCEPT = '.ged,.gedcom,.zip,.gdz'

/** What the archive's pages say while an import or undo runs (the archive is read-only). */
export function archiveReadOnlyText(job: ImportActivity['job']): string {
  return `${job === 'undo' ? 'Undo' : 'Import'} in progress — editing resumes when it finishes`
}

const FAILURES: Record<string, string> = {
  'import.too_large': 'Larger than the archive takes for an import',
  'import.not_startable': 'This upload can no longer be started',
  'import.not_undoable': 'Only a finished import can be undone',
  'import.changed': 'Something this import made was changed since; remove or merge it by hand',
  'file.too_large': 'Larger than the archive takes',
  'file.unsupported_type': 'Not a photo, scan or document the archive takes',
  'missing_media.not_found': 'This file is no longer missing',
  'media.limit_reached': 'The archive holds as many photos as it may',
  insufficient_storage: "The server's disk is full; nothing was stored",
}

/** What a failed upload says to the person who sent it. */
export function importFailureMessage(failure: UploadFailure): string {
  if (FAILURES[failure.code]) return FAILURES[failure.code]!
  if (failure.code === 'import.unreadable') return failure.message || 'The file cannot be read'
  if (failure.status === 413) return FAILURES['import.too_large']!
  if (failure.status === 0) return 'Could not reach the server'
  if (failure.status >= 500) return 'The server could not read it; try again'
  return failure.message || 'Could not be uploaded'
}

async function post(
  url: string,
  body: FormData | Blob,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
  contentType?: string,
): Promise<{ status: number; text: string }> {
  let answer = await send(body, onProgress, signal, url, contentType)
  if (answer.status === 401 && (await transport.refreshTokens())) {
    answer = await send(body, onProgress, signal, url, contentType)
  }
  return answer
}

/** The file to `POST /api/imports/gedcom` as the raw body; resolves to its preview. */
export async function uploadGedcom(
  file: File,
  onProgress: (fraction: number) => void = () => {},
  signal?: AbortSignal,
): Promise<ImportRecord> {
  const url = `/api/imports/gedcom?name=${encodeURIComponent(file.name.slice(0, 255))}`
  const answer = await post(url, file, onProgress, signal, 'application/octet-stream')
  if (answer.status === 201) return JSON.parse(answer.text) as ImportRecord
  throw failureOf(answer.status, answer.text)
}

/** What a missing file is shown with: «Birth · 1901 (Taras Bilyk)». */
export function targetText(target: MissingTarget): string {
  return target.detail ? `${target.label} (${target.detail})` : target.label
}

/** A file an import was missing, or a ZIP holding several of them; for `entry` whatever
 * the file is called. */
export async function attachMissing(
  file: File,
  onProgress: (fraction: number) => void = () => {},
  signal?: AbortSignal,
  entry?: string,
): Promise<AttachResult> {
  const zip = /\.(zip|gdz)$/i.test(file.name)
  let answer
  if (zip && !entry) {
    answer = await post('/api/missing-media/zip', file, onProgress, signal, 'application/zip')
  } else {
    const form = new FormData()
    if (entry) form.append('entry_id', entry)
    form.append('file', file, file.name)
    answer = await post('/api/missing-media/files', form, onProgress, signal)
  }
  if (answer.status === 200) return JSON.parse(answer.text) as AttachResult
  throw failureOf(answer.status, answer.text)
}

export const STATUS_LABELS: Record<ImportStatus, string> = {
  ready: 'Ready to import',
  queued: 'Waiting to start',
  running: 'Importing',
  done: 'Imported',
  failed: 'Stopped',
  cancelled: 'Cancelled',
  undoing: 'Undoing',
  undone: 'Undone',
}

export const STATUS_TONES: Record<
  ImportStatus,
  'neutral' | 'brand' | 'info' | 'success' | 'warning' | 'danger'
> = {
  ready: 'brand',
  queued: 'info',
  running: 'info',
  done: 'success',
  failed: 'danger',
  cancelled: 'neutral',
  undoing: 'warning',
  undone: 'neutral',
}

/** Cancelled after a write slipped in while it ran: the server kept what it had imported
 * rather than delete edited records (audit B-P1-2). */
export function keptOnCancel(job: Pick<ImportRecord, 'status' | 'done'>): boolean {
  return job.status === 'cancelled' && job.done > 0
}

export const KEPT_ON_CANCEL_TEXT =
  'Cancelled part-way: what it had imported stays, because some of it was edited meanwhile.'

export function isActive(job: Pick<ImportRecord, 'status'>): boolean {
  return job.status === 'queued' || job.status === 'running' || job.status === 'undoing'
}

const WARNING_LABELS: Record<string, string> = {
  date_as_phrase: 'dates kept as written (not a GEDCOM date)',
  date_local_form: 'dates in a local form (read, the original kept as the phrase)',
  broken_pointer: 'links to records that are not in the file',
  unknown_tag: 'standard tags kept as they are',
  value_cut: 'texts cut to the archive’s length',
  line_joined:
    'names, titles and places written on several lines or with control characters (made one line)',
  duplicate_xref: 'records with the same id (the first is used)',
  one_sided_link: 'family links written on one side only (completed)',
  families_merged: 'families with the same two partners (merged)',
  link_cycle: 'child links that would make someone their own ancestor (left out)',
  link_birth_parents: 'child links that would give a third birth parent (left out)',
  link_child_is_partner: 'child links to a family the child is a partner in (left out)',
  step_link_merged:
    'step links a marriage already shows (left out: a step-parent is a parent’s partner)',
  step_link_split:
    'step links moved to a family of the child’s own parent (the step-parent stays that parent’s partner)',
  step_link_foster: 'step links no marriage shows (kept as foster)',
  extra_partner: 'third partners of a family (left out)',
  same_partner_twice: 'families with the same person twice',
  too_many_names: 'people with more than 50 names (the rest left out)',
  too_many_children: 'families with more than 100 children (the rest left out)',
  too_many_citations: 'facts with more than 50 citations (the rest left out)',
  too_many_files: 'media records with more than 10 files (the rest left out)',
  too_many_media_links: 'records with more than 200 media links (the rest left out)',
  media_without_file: 'media records without a file',
  empty_citation: 'empty citations',
  bad_coordinates: 'place coordinates that could not be read',
  unreadable_lines: 'lines that are not GEDCOM (skipped)',
  wrapped_lines: 'lines without a level, joined to the text above',
  long_values_cut: 'very long texts cut',
  unstorable_characters: 'NUL or broken characters removed',
  undecodable_characters: 'characters that did not decode (shown as �)',
  no_header: 'no HEAD record',
}

export function warningLabel(code: string): string {
  return WARNING_LABELS[code] ?? code.replaceAll('_', ' ')
}

/** The review rows that matter less than the ones the screen shows on its own. */
export function otherWarnings(preview: ImportPreview) {
  const shown = new Set(['date_as_phrase', 'date_local_form', 'broken_pointer', 'unknown_tag'])
  return preview.warnings.filter((warning) => !shown.has(warning.code))
}

export function warningCount(preview: ImportPreview, code: string): number {
  return preview.warnings.find((warning) => warning.code === code)?.count ?? 0
}

export function warningExamples(preview: ImportPreview, code: string): string[] {
  return preview.warnings.find((warning) => warning.code === code)?.examples ?? []
}

/** A disagreement of the file's families (`relation_conflicts`) by its child and parent. */
export function relationKey(row: Pick<ImportRelationConflict, 'child' | 'parent'>): string {
  return `${row.child} ${row.parent}`
}

/** What starting the import sends: for each disagreement the claim picked, else the
 * preview's; nothing when the families agree. */
export function startInput(
  preview: ImportPreview | null | undefined,
  picked: Record<string, ChildRelation>,
): ImportStartInput | undefined {
  const rows = preview?.relation_conflicts ?? []
  if (!rows.length) return undefined
  return {
    relations: rows.map((row) => ({
      child: row.child,
      parent: row.parent,
      relation: picked[relationKey(row)] ?? row.chosen,
    })),
  }
}

export const ENCODING_LABELS: Record<string, string> = {
  'utf-8': 'UTF-8',
  'utf-16-le': 'UTF-16 LE',
  'utf-16-be': 'UTF-16 BE',
  ansel: 'ANSEL',
  ascii: 'ASCII',
  'windows-1251': 'Windows-1251 (Cyrillic)',
  'windows-1252': 'Windows-1252 (Western)',
  'ibm-pc': 'IBM PC (437)',
  macintosh: 'Mac Roman',
}

export function resultNumber(job: ImportRecord, key: string): number {
  const value = (job.result as Record<string, unknown>)[key]
  return typeof value === 'number' ? value : 0
}

export function firstPersonId(job: ImportRecord): string | null {
  const value = (job.result as Record<string, unknown>).first_person_id
  return typeof value === 'string' ? value : null
}

const CHANGED_KINDS = [
  ['person', 'person', 'people'],
  ['family', 'family', 'families'],
  ['event', 'event', 'events'],
  ['place', 'place', 'places'],
  ['source', 'source', 'sources'],
  ['repository', 'repository', 'repositories'],
  ['media', 'photo or scan', 'photos and scans'],
] as const

/** Why an import can no longer be undone; '' while nothing it made was touched. */
export function changedSinceText(changed: ImportChanges | null | undefined): string {
  if (!changed) return ''
  const parts: string[] = []
  const records = countsText(CHANGED_KINDS.map(([key, one, many]) => [changed[key], one, many]))
  const total = CHANGED_KINDS.reduce((sum, [key]) => sum + changed[key], 0)
  if (records) parts.push(`${records} from this file ${total === 1 ? 'was' : 'were'} changed since`)
  if (changed.merged)
    parts.push(`its people took part in ${count(changed.merged, 'merge', 'merges')}`)
  if (changed.home === 1) parts.push('one of its people is a Home person')
  else if (changed.home) parts.push(`${changed.home} of its people are Home people`)
  if (!parts.length) return ''
  const joined =
    parts.length < 2 ? parts[0] : `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`
  return `Undo is off: ${joined}. Remove or merge them by hand.`
}
