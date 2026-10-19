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
