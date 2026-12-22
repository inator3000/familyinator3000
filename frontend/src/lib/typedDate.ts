import { isApiError } from '@inator3000/ui-kit/api'
import { useRequestGate } from '@inator3000/ui-kit/v2'
import { computed, onScopeDispose, type Ref, ref, watch } from 'vue'
import { api } from '../api/client'
import type { DateRead, DateValue } from '../api/contracts'
import { dateKey } from './dates'
import { validationMessage } from './errors'

/**
 * What the server reads a typed date as. The app has one reader of dates, the server's: a
 * form shows its answer («Reads as abt. 1930») or its reason for refusing, never its own
 * guess. `typed` is null while there is nothing to read; only the newest text's answer
 * counts. `reading` is null until it is there, `error` is empty when the server cannot say
 * (the save still checks the date).
 */
export function useTypedDate(typed: Readonly<Ref<DateValue | null>>) {
  const answer = ref<{ key: string; date: DateRead | null; error: string } | null>(null)
  const gate = useRequestGate({ abortable: true })
  let timer: ReturnType<typeof setTimeout> | undefined
  const key = computed(() => dateKey(typed.value))

  watch(
    key,
    (current) => {
      clearTimeout(timer)
      gate.invalidate()
      const date = typed.value
      if (!date?.text) return
      timer = setTimeout(async () => {
        const request = gate.start()
        try {
          const read = await api.previewDate(date, { signal: request.signal })
          if (request.isCurrent()) answer.value = { key: current, date: read, error: '' }
        } catch (error) {
          if (!request.isCurrent()) return
          const refused = isApiError(error) && error.status === 422
          answer.value = {
            key: current,
            date: null,
            error: refused ? validationMessage(error) || 'Not a date' : '',
          }
        }
      }, 300)
    },
    { immediate: true },
  )
  onScopeDispose(() => clearTimeout(timer))

  const current = computed(() => (answer.value?.key === key.value ? answer.value : null))
  return {
    reading: computed(() => current.value?.date ?? null),
    error: computed(() => current.value?.error ?? ''),
    /** Typed and not answered yet. */
    pending: computed(() => !!typed.value?.text && !current.value),
  }
}
