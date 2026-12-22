import {
  isNotFoundFailure,
  type RecordChange,
  recordChange,
  requestFailureMessage,
} from '@inator3000/ui-kit/v2'
import { computed, type Ref, reactive, ref } from 'vue'
import type { PlaceAt, PlaceRef } from '../api/contracts'
import { placeRefOf } from './places'

/**
 * Something typed into a form, kept while the newer version takes the form over: named and
 * worded for the reader, put into the form again only when asked.
 */
export interface TypedPart {
  /** One per field or row: a later round's replaces an earlier one's. */
  key: string
  label: string
  /** The typed text, to read and copy; empty: the field was cleared. */
  text: string
  /** Shown instead of a text that is no text of the user's («Removed»). */
  note?: string
  /** The form says the same already: nothing to put back. */
  same: () => boolean
  /** Puts it into the form; answers how to take it out again. */
  restore: () => () => void
}

const GONE =
  'This record is no longer in the archive. Copy what you need from the form before you close it.'
/** The record is not in the answer it was looked for in. */
export class RecordGone extends Error {
  constructor() {
    super(GONE)
  }
}

export interface KeptPart extends TypedPart {
  undo: (() => void) | null
}

/**
 * A plain field of a form that no longer holds what it was opened with; none when it does.
 * `show` words the value; `id` tells two values with the same words apart.
 */
export function fieldPart<T>(
  key: string,
  label: string,
  field: Ref<T>,
  was: T,
  show: (value: T) => string = (value) => String(value ?? '').trim(),
  id: (value: T) => string = show,
): TypedPart[] {
  const typed = field.value
  if (id(typed) === id(was)) return []
  return [
    {
      key,
      label,
      text: show(typed),
      same: () => id(field.value) === id(typed),
      restore: () => {
        const newer = field.value
        field.value = typed
        return () => {
          field.value = newer
        }
      },
    },
  ]
}

/** `fieldPart` for a picked place. */
export function placePart(
  field: Ref<PlaceRef | null>,
  was: PlaceAt | null | undefined,
): TypedPart[] {
  return fieldPart(
    'place',
    'Place',
    field,
    was ? placeRefOf(was) : null,
    (value) => value?.full_name ?? '',
    (value) => value?.id ?? '',
  )
}

/**
 * The order the user gave a list's recorded rows, when they moved any. `id` names a row across
 * versions (null: a new one); a row only one version has keeps its place after the others.
 */
export function orderPart<R>(
  label: string,
  list: Ref<R[]>,
  was: string[],
  id: (row: R) => string | null,
  words: (row: R) => string,
): TypedPart[] {
  const typed = list.value.filter((row) => id(row) !== null)
  const order = typed.map((row) => id(row)!)
  if (order.join('\n') === was.filter((one) => order.includes(one)).join('\n')) return []
  const place = (row: R) => {
    const at = order.indexOf(id(row) ?? '')
    return at < 0 ? order.length : at
  }
  const sorted = (rows: R[]) => [...rows].sort((one, other) => place(one) - place(other))
  return [
    {
      key: `order-${label}`,
      label,
      text: typed.map(words).filter(Boolean).join('\n'),
      same: () => sorted(list.value).every((row, index) => row === list.value[index]),
      restore: () => {
        const newer = [...list.value]
        list.value = sorted(newer)
        return () => {
          const now = list.value
          list.value = [
            ...newer.filter((row) => now.includes(row)),
            ...now.filter((row) => !newer.includes(row)),
          ]
        }
      },
    },
  ]
}

/**
 * The save of a form opened before someone else's save: refused with who and when
 * (`change`), then, once asked, the newer version in the form and what was typed beside it
 * (`kept`). Nothing is put together by itself.
 */
export function useEditConflict<T>(options: {
  /** The record as it is now. */
  load: () => Promise<T>
  /** What the form holds that the version it was opened with did not, before `fill`. */
  typed: () => TypedPart[]
  /** Puts the newer version into the form; the next save goes by it. */
  fill: (record: T) => void
}) {
  const change = ref<RecordChange | null>(null)
  /** The change whose version the form shows now. */
  const loaded = ref<RecordChange | null>(null)
  const kept = ref<KeptPart[]>([]) as Ref<KeptPart[]>
  const loading = ref(false)
  const failure = ref('')
  // A newer version asked for by a form since closed must not fill the next one.
  let round = 0

  function reset() {
    round++
    change.value = null
    loaded.value = null
    kept.value = []
    loading.value = false
    failure.value = ''
  }

  /** Whether a failed save was refused for a newer version: then the form says so. */
  function refused(error: unknown): boolean {
    change.value = recordChange(error)
    failure.value = ''
    return change.value !== null
  }

  async function loadNewer() {
    if (loading.value) return
    const mine = round
    loading.value = true
    failure.value = ''
    try {
      const record = await options.load()
      if (mine !== round) return
      const typed = options.typed()
      const again = new Set(typed.map((part) => part.key))
      // Left from an earlier round and not put back: still nowhere but here.
      const earlier = kept.value.filter((part) => !part.undo && !again.has(part.key))
      options.fill(record)
      kept.value = [...earlier, ...typed.map((part) => ({ ...part, undo: null }))].filter(
        (part) => !part.same(),
      )
      loaded.value = change.value
      change.value = null
    } catch (error) {
      if (mine !== round) return
      failure.value = isNotFoundFailure(error)
        ? GONE
        : error instanceof RecordGone
          ? error.message
          : requestFailureMessage(error, 'The newer version could not be loaded')
    } finally {
      if (mine === round) loading.value = false
    }
  }

  function putBack(part: KeptPart) {
    if (!part.undo) part.undo = part.restore()
  }
  function takeOut(part: KeptPart) {
    part.undo?.()
    part.undo = null
  }

  /** Typed text that is only in the list: closing the form would lose it. */
  const holds = computed(() => kept.value.some((part) => !part.undo))

  return reactive({
    change,
    loaded,
    kept,
    loading,
    failure,
    holds,
    reset,
    refused,
    loadNewer,
    putBack,
    takeOut,
  })
}

export type EditConflict = ReturnType<typeof useEditConflict>
