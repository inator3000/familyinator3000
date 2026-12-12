import {
  createApiSearchSource,
  type GlobalSearchSource,
  type NavEntry,
  navSearchSource,
} from '@inator3000/ui-kit/v2'
import { searchRequest } from '../api/client'

/** The shell's "/" dialog: people, places and sources from `GET /api/search`
 * (the backend's providers, in its order), then the app's pages. */
export function searchSources(pages: readonly NavEntry[]): GlobalSearchSource[] {
  return [
    createApiSearchSource({
      request: searchRequest,
      scopes: [
        { key: 'people', label: 'People' },
        { key: 'places', label: 'Places' },
        { key: 'sources', label: 'Sources' },
      ],
    }),
    navSearchSource(pages, { empty: 'scope' }),
  ]
}
