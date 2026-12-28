import { usePolling } from '@inator3000/ui-kit/v2'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, onArchiveReadOnly, workspaceStore } from '../api/client'
import type { ImportActivity } from '../api/contracts'

/** How often the state is read while an import or undo runs, and at most when idle. */
const ACTIVE_POLL_MS = 2_000
const IDLE_CHECK_MS = 15_000

/**
 * Whether an import or undo of the archive runs now: meanwhile the archive is
 * read-only, so every page says so and its edit actions are off. It is read when the app
 * opens and on a page change (at most every `IDLE_CHECK_MS`), polled while a job runs, and
 * read at once when a write answers 409 `import.in_progress` or the import flow starts one.
 * What is known belongs to one archive: a switch to another asks at once.
 */
export const useArchiveImportStore = defineStore('archiveImport', () => {
  const activity = ref<ImportActivity | null>(null)
  const active = computed(() => activity.value?.active === true)
  const job = computed(() => activity.value?.job ?? null)
  /** "45% · 1,200 of 2,650 records" of a running import; '' for an undo or before it counts. */
  const progressText = computed(() => {
    const job = activity.value
    if (!job?.active || job.job !== 'import' || job.total <= 0) return ''
    const percent = Math.min(100, Math.floor((job.done / job.total) * 100))
    return `${percent}% · ${job.done.toLocaleString('en')} of ${job.total.toLocaleString('en')} records`
  })

  let checkedAt = 0
  let checkedArchive = workspaceStore.activeWorkspaceId

  async function read(): Promise<void> {
    checkedAt = Date.now()
    const archive = workspaceStore.activeWorkspaceId
    checkedArchive = archive
    const switched = () => workspaceStore.activeWorkspaceId !== archive
    try {
      const answer = await api.importActivity()
      if (!switched()) activity.value = answer
    } catch {
      // Unknown: keep what was known; a running job is asked again at the next tick.
    }
    // Switched while it was asked: `check` could not ask then (one request at a time).
    if (switched() && workspaceStore.activeWorkspaceId !== null) await read()
  }

  // Polled while a job runs, not in a hidden tab (read at once when it shows again).
  const polling = usePolling(read, {
    intervalMs: ACTIVE_POLL_MS,
    immediate: false,
    enabled: active,
  })

  /** Read the state now (one request at a time). */
  function refresh(): Promise<void> {
    return polling.refresh()
  }

  /** On a page change or a switch of archives: read it unless it is being polled or was
   * read a moment ago for this archive. */
  function check(): Promise<void> {
    if (checkedArchive !== workspaceStore.activeWorkspaceId) reset()
    if (active.value || Date.now() - checkedAt < IDLE_CHECK_MS) return Promise.resolve()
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
    activity.value = null
    checkedAt = 0
    checkedArchive = workspaceStore.activeWorkspaceId
  }

  onArchiveReadOnly(foundReadOnly)

  return { activity, active, job, progressText, refresh, check, foundReadOnly, reset }
})
