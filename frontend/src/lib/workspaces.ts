import type { WorkspaceContents } from '../api/contracts'
import { formatBytes } from './media'

/** What each role may do in an archive, for the invite's role picker. */
export const ROLE_HINTS = {
  owner: 'Everything, members and deletion too',
  editor: 'Adds and changes people, places, sources and photos',
  viewer: 'Only looks',
} as const

function count(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

/** "214 people · 3 families · 12 places · 9 sources · 40 photos and scans (1.3 GB)". */
export function contentsSummary(contents: WorkspaceContents): string {
  const parts = [
    count(contents.people, 'person', 'people'),
    count(contents.families, 'family', 'families'),
    count(contents.places, 'place'),
    count(contents.sources, 'source'),
  ]
  if (contents.media > 0) {
    parts.push(
      `${count(contents.media, 'photo or scan', 'photos and scans')} (${formatBytes(contents.file_bytes)})`,
    )
  }
  return parts.join(' · ')
}
