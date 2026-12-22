import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { isNotFoundFailure, requestFailureMessage } from '@inator3000/ui-kit/api'
import { useScopedLoader } from '@inator3000/ui-kit/v2'

const APP = 'Familyinator3000'

interface Loaded<T> {
  record: T
  /** What else came with it: put on the page together with the record. */
  show?: () => void
}

interface RecordPageOptions<T> {
  /** Asks the server for the record with this id, and whatever else the page needs with it. The
   * signal ends the request once the page has moved on. */
  load: (id: string, request: { signal: AbortSignal }) => Promise<Loaded<T>>
  /** «This person could not be loaded»: the words before the reason. */
  failure: string
  /** What the browser's tab and history call the record. */
  title: (record: T) => string
  /** The page's address for an id: a merged record's old link moves to the one that stays. */
  path: (id: string) => string
  /** The address names another record: what the page kept about the last one goes. */
  cleared?: () => void
}

/**
 * A record's page (a person, a place, a source, an event): it loads the record its address
 * names, and never shows one under another's address. When the id changes the old record goes
 * at once, and the page says that it is loading, that there is no such record, or that it
 * could not be loaded, with «Try again» (`RecordPageState`). `load` also reads the same record
 * again after a change: it stays on the page meanwhile, and if that fails too.
 */
export function useRecordPage<T extends { id: string }>(options: RecordPageOptions<T>) {
  const route = useRoute()
  const router = useRouter()
  const id = computed(() => String(route.params.id ?? ''))
  const record = shallowRef<T | null>(null)
  const notFound = ref(false)
  const {
    loading,
    error,
    load: read,
  } = useScopedLoader<string, Loaded<T>>({
    // On the way to another page the route has no id: nothing to load.
    scope: () => id.value || null,
    load: (recordId, { signal }) => options.load(recordId, { signal }),
    apply: (answer, asked) => {
      if (answer.record.id !== asked) {
        void router.replace({ path: options.path(answer.record.id), query: route.query })
        return
      }
      record.value = answer.record
      answer.show?.()
    },
    reset: () => {
      record.value = null
      notFound.value = false
      options.cleared?.()
    },
    errorMessage: (failed) => {
      notFound.value = isNotFoundFailure(failed)
      return requestFailureMessage(failed, options.failure)
    },
  })
  const failure = computed(() => error.value ?? '')
  function load() {
    notFound.value = false
    return read()
  }

  // The tab says whose page it is. Every navigation sets the route's own title («Person»), one
  // that only changes the query or closes a dialog over the page too, so it is set again after it.
  function name() {
    const shown = record.value
    if (shown && router.currentRoute.value.path === options.path(shown.id))
      document.title = `${options.title(shown)} - ${APP}`
  }
  watch(record, name, { flush: 'post' })
  onScopeDispose(router.afterEach(name))

  return { id, record, loading, failure, notFound, load }
}
