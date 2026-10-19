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
import type { components } from '../api/generated/openapi'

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
    place_text: text(draft.place_text),
    url: text(draft.url),
    note: text(draft.note),
  }
}
