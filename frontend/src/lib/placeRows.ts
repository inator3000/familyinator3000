import { useCursorPager } from '@inator3000/ui-kit/v2'
import { computed, watch } from 'vue'
import { type ApiRequestOptions, requestFailureMessage } from '@inator3000/ui-kit/api'

interface Rows<T> {
  items: readonly T[]
  next_cursor: string | null
  has_more: boolean
}

/** One list of a place's page: the rows that came with the page, then the next ones as they
 * are asked for. `first` is the page's own (null: no place loaded); a new one starts over. */
export function usePlaceRows<T>(
  first: () => { items: readonly T[]; cursor: string | null } | null,
  fetchRows: (
    cursor: string | undefined,
    init: Pick<ApiRequestOptions, 'signal'>,
  ) => Promise<Rows<T>>,
) {
  // The page's own rows are used once: a list started over (its cursor refused, since it has
  // changed) reads its first rows again.
  let fresh = first()
  const pager = useCursorPager<T>({
    fetchPage: (cursor, { signal }) => {
      const own = cursor === null ? fresh : null
      fresh = null
      if (own) {
        return Promise.resolve({
          items: own.items,
          next_cursor: own.cursor,
          has_more: own.cursor !== null,
        })
      }
      return fetchRows(cursor ?? undefined, { signal })
    },
    errorMessage: (error) => requestFailureMessage(error, 'More could not be loaded'),
  })
  watch(
    first,
    (rows) => {
      fresh = rows
      if (rows) void pager.reset()
      else pager.clear()
    },
    { immediate: true },
  )
  return {
    items: computed(() => pager.items.value),
    hasMore: pager.hasMore,
    loading: pager.loadingMore,
    failure: pager.loadMoreError,
    more: () => void pager.append(),
  }
}
