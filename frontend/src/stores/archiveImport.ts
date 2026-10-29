import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, onArchiveReadOnly } from '../api/client'
import type { ImportActivity } from '../api/contracts'

/** How often the state is read while an import or undo runs, and at most when idle. */
export const ACTIVE_POLL_MS = 2_000
export const IDLE_CHECK_MS = 15_000

/**
 * Whether an import or undo of the archive runs now (Misaka 20484): meanwhile the archive is
 * read-only, so every page says so and its edit actions are off. It is read when the app
 * opens and on a page change (at most every `IDLE_CHECK_MS`), polled while a job runs, and
 * read at once when a write answers 409 `import.in_progress` or the import flow starts one.
 */
export const useArchiveImportStore = defineStore('archiveImport', () => {
  const activity = ref<ImportActivity | null>(null)
  const active = computed(() => activity.value?.active === true)
  /** "45% · 1,200 of 2,650 records" of a running import; '' for an undo or before it counts. */
  const progressText = computed(() => {
    const job = activity.value
    if (!job?.active || job.job !== 'import' || job.total <= 0) return ''
    const percent = Math.min(100, Math.floor((job.done / job.total) * 100))
    return `${percent}% · ${job.done.toLocaleString('en')} of ${job.total.toLocaleString('en')} records`
  })

  let timer: ReturnType<typeof setTimeout> | null = null
  let checkedAt = 0
  let reading: Promise<void> | null = null

  function stop() {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  async function read(): Promise<void> {
    stop()
    checkedAt = Date.now()
    try {
      activity.value = await api.importActivity()
    } catch {
      // Unknown: keep what was known; a running job is asked again below.
    }
    if (active.value) timer = setTimeout(() => void refresh(), ACTIVE_POLL_MS)
  }

  /** Read the state now (one request at a time). */
  function refresh(): Promise<void> {
    reading ??= read().finally(() => (reading = null))
    return reading
  }

  /** On a page change: read it unless that was done a moment ago or it is being polled. */
  function check(): Promise<void> {
    if (timer !== null || reading || Date.now() - checkedAt < IDLE_CHECK_MS) {
      return reading ?? Promise.resolve()
    }
    return refresh()
  }

  /** A write found the archive read-only: say so at once, then read how far it is. */
  function foundReadOnly() {
    if (!active.value) {
      activity.value = { active: true, job: null, import_id: null, done: 0, total: 0 }
    }
    void refresh()
  }

  function reset() {
    stop()
    activity.value = null
    checkedAt = 0
  }

  onArchiveReadOnly(foundReadOnly)

  return { activity, active, progressText, refresh, check, foundReadOnly, reset }
})
