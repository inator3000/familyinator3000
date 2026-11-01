import type { Component } from 'vue'
import {
  BookOutline,
  DocumentOutline,
  DocumentTextOutline,
  GlobeOutline,
  ImageOutline,
  LibraryOutline,
  MailOutline,
  MicOutline,
  NewspaperOutline,
  PeopleOutline,
  ShieldOutline,
} from '@vicons/ionicons5'
import type { PlaceRef } from '../api/contracts'
import type { components } from '../api/generated/openapi'
import { placeRefOf } from './places'

export type SourceKind = components['schemas']['SourceKind']
export type CitationQuality = components['schemas']['CitationQuality']
export type ProofState = components['schemas']['ProofState']

/** Every kind in the order the pickers offer them. */
export const SOURCE_KINDS: { value: SourceKind; label: string; icon: Component }[] = [
  { value: 'church_record', label: 'Church record', icon: LibraryOutline },
  { value: 'civil_record', label: 'Civil record', icon: DocumentTextOutline },
  { value: 'census', label: 'Census', icon: PeopleOutline },
  { value: 'military_record', label: 'Military record', icon: ShieldOutline },
  { value: 'letter', label: 'Letter', icon: MailOutline },
  { value: 'interview', label: 'Interview', icon: MicOutline },
  { value: 'photo', label: 'Photo', icon: ImageOutline },
  { value: 'newspaper', label: 'Newspaper', icon: NewspaperOutline },
  { value: 'book', label: 'Book', icon: BookOutline },
  { value: 'website', label: 'Website', icon: GlobeOutline },
  { value: 'other', label: 'Other', icon: DocumentOutline },
]

const KIND_BY_VALUE = new Map(SOURCE_KINDS.map((kind) => [kind.value, kind]))

export function sourceKindLabel(kind: SourceKind): string {
  return KIND_BY_VALUE.get(kind)?.label ?? 'Other'
}

export function sourceKindIcon(kind: SourceKind): Component {
  return KIND_BY_VALUE.get(kind)?.icon ?? DocumentOutline
}

/** GEDCOM QUAY 3, 2, 1, 0. */
export const CITATION_QUALITIES: { value: CitationQuality; label: string; hint: string }[] = [
  { value: 'primary', label: 'Primary', hint: 'Made at the time by someone who was there' },
  { value: 'secondary', label: 'Secondary', hint: 'Written later or from what others said' },
  { value: 'questionable', label: 'Questionable', hint: 'Doubtful or hard to read' },
  { value: 'unreliable', label: 'Unreliable', hint: 'Known to be wrong in places' },
]

export function qualityLabel(quality: CitationQuality | null | undefined): string | null {
  if (!quality) return null
  return CITATION_QUALITIES.find((item) => item.value === quality)?.label ?? null
}

/** The legend's words, the same on every screen. */
export const PROOF_LABELS: Record<ProofState, string> = {
  confirmed: 'Confirmed',
  unconfirmed: 'No source',
  conflicting: 'Conflict',
}

type SourceCreate = components['schemas']['SourceCreate']

/** Where a source is kept, as a form holds it. */
export type RepositoryChoice =
  | { mode: 'none' }
  | { mode: 'existing'; id: string }
  | { mode: 'new'; name: string; short_name: string }

/** A source's fields as a form holds them (``SourceFields.vue``'s v-model). */
export interface SourceDraft {
  title: string
  kind: SourceKind
  author: string
  repository: RepositoryChoice
  call_number: string
  date_text: string
  /** Where it was made, by today's names (``place_id``). */
  place: PlaceRef | null
  /** The place in the source's own words. */
  place_text: string
  url: string
  note: string
}

export function emptySourceDraft(): SourceDraft {
  return {
    title: '',
    kind: 'other',
    author: '',
    repository: { mode: 'none' },
    call_number: '',
    date_text: '',
    place: null,
    place_text: '',
    url: '',
    note: '',
  }
}

function text(value: string): string | null {
  const trimmed = value.trim()
  return trimmed ? trimmed : null
}

/** The body of ``POST /sources`` (or a citation's inline ``source``). */
export function sourceCreatePayload(draft: SourceDraft): SourceCreate {
  const repository = draft.repository
  return {
    title: draft.title.trim(),
    kind: draft.kind,
    author: text(draft.author),
    repository_id: repository.mode === 'existing' ? repository.id : null,
    repository:
      repository.mode === 'new'
        ? { name: repository.name.trim(), short_name: text(repository.short_name) }
        : null,
    call_number: text(draft.call_number),
    date: text(draft.date_text) ? { text: draft.date_text.trim() } : null,
    place_id: draft.place?.id ?? null,
    place_text: text(draft.place_text),
    url: text(draft.url),
    note: text(draft.note),
  }
}

type SourcePatch = components['schemas']['SourcePatch']
type SourceOut = components['schemas']['SourceOut']
type RepositoryRef = components['schemas']['RepositoryRefOut']

/** "DAPO" when the repository has a short name, else its name. */
export function repositoryShort(repository: RepositoryRef | null | undefined): string {
  if (!repository) return ''
  return repository.short_name || repository.name
}

/** A saved source as the form holds it (the edit sheet's starting point). */
export function sourceDraftFrom(source: SourceOut): SourceDraft {
  return {
    title: source.title,
    kind: source.kind,
    author: source.author ?? '',
    repository: source.repository
      ? { mode: 'existing', id: source.repository.id }
      : { mode: 'none' },
    call_number: source.call_number ?? '',
    date_text: source.date ? (source.date.phrase ?? source.date.display) : '',
    place: source.place ? placeRefOf(source.place) : null,
    place_text: source.place_text ?? '',
    url: source.url ?? '',
    note: source.note ?? '',
  }
}

/** The body of ``PATCH /sources/{id}``: only the fields that differ from ``before``. */
export function sourcePatchPayload(before: SourceDraft, draft: SourceDraft): SourcePatch {
  const was = sourceCreatePayload(before)
  const now = sourceCreatePayload(draft)
  const patch: SourcePatch = {}
  if (now.title !== was.title) patch.title = now.title
  if (now.kind !== was.kind) patch.kind = now.kind
  for (const key of ['author', 'call_number', 'place_id', 'place_text', 'url', 'note'] as const) {
    if (now[key] !== was[key]) patch[key] = now[key]
  }
  if ((now.date?.text ?? null) !== (was.date?.text ?? null)) patch.date = now.date
  const repository = draft.repository
  if (repository.mode === 'new') patch.repository = now.repository
  else if (now.repository_id !== was.repository_id) patch.repository_id = now.repository_id
  return patch
}

/** A form field's message: the exact path, or the first one below it (`date` ← `date.text`). */
export function problemAt(problems: Record<string, string>, key: string): string {
  if (problems[key]) return problems[key]
  const below = Object.keys(problems).find((path) => path.startsWith(`${key}.`))
  return below ? problems[below]! : ''
}

/**
 * The messages below a prefix, keyed relative to it: `citations.0.source.title` under
 * `citations.0.source` is `title` (what ``SourceFields`` takes as ``problems``).
 * @public for the citation forms.
 */
export function problemsUnder(
  problems: Record<string, string>,
  prefix: string,
): Record<string, string> {
  const found: Record<string, string> = {}
  for (const [path, message] of Object.entries(problems)) {
    if (path.startsWith(`${prefix}.`)) found[path.slice(prefix.length + 1)] = message
  }
  return found
}

/** Whether a source's link opens as a link: a stored or imported value can be anything
 * (it stays as it is for GEDCOM), and only a web address may reach an `href`. */
export function isWebLink(url: string): boolean {
  // The two slashes too: `https:foo` would open inside this app, against the page's address.
  if (!/^\s*https?:\/\//i.test(url)) return false
  try {
    new URL(url)
    return true
  } catch {
    return false
  }
}
