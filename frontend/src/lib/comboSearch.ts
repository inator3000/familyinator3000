import { computed, type Ref, shallowRef } from 'vue'
import { type RecordSearchAnswer, useRecordSearch } from '@inator3000/ui-kit/v2'

export interface ComboOption {
  value: string
  label: string
}

/**
 * A filter's ComboBox over the archive's records: the first of them until something is typed,
 * then the server's search. The chosen one stays among the options, so it keeps its label. The
 * words of an empty list tell «still searching» and «failed» from «nothing found».
 */
export function useComboSearch<T>(options: {
  search: (q: string | undefined, signal: AbortSignal) => Promise<RecordSearchAnswer<T>>
  option: (record: T) => ComboOption
  chosen: Ref<string | null>
  /** Whether it asks at all: a field that waits to be opened. */
  active?: Ref<boolean>
}) {
  const { query, status, items, error, loading } = useRecordSearch<T>({
    active: options.active,
    search: (q, { signal }) => options.search(q, signal),
    suggest: ({ signal }) => options.search(undefined, signal),
  })
  /** The chosen record, told by `keep` (a pick) or by the page (an address with only its id). */
  const kept = shallowRef<ComboOption | null>(null)
  const found = computed(() =>
    status.value === 'none' || status.value === 'failed' ? [] : items.value.map(options.option),
  )
  const list = computed<ComboOption[]>(() => {
    const chosen = kept.value?.value === options.chosen.value ? kept.value : null
    return chosen && !found.value.some((one) => one.value === chosen.value)
      ? [chosen, ...found.value]
      : found.value
  })
  /** Remembers the chosen one's label before the options move on. */
  function keep(option: ComboOption | undefined) {
    if (option) kept.value = option
  }
  const emptyText = computed(() =>
    status.value === 'failed' ? (error.value ?? '') : 'Nothing found',
  )

  return { query, options: list, loading, emptyText, keep }
}
