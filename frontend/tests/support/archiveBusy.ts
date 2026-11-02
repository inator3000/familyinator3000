import { flushPromises } from '@vue/test-utils'
import { vi } from 'vitest'
import { api } from '../../src/api/client'
import type { ImportActivity } from '../../src/api/contracts'
import { useArchiveImportStore } from '../../src/stores/archiveImport'

/** An import runs, and the server says so, until `check` has looked at the page (Misaka 20484). */
export async function whileAnImportRuns(check: () => void | Promise<void>) {
  const busy = { active: true, job: 'import', import_id: 'j1', done: 1, total: 2 } as ImportActivity
  const read = vi.spyOn(api, 'importActivity').mockResolvedValue(busy)
  const archive = useArchiveImportStore()
  archive.activity = busy
  await flushPromises()
  await check()
  archive.activity = null
  read.mockRestore()
}
