import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, workspaceStore } from '../api/client'
import type { NameSettings } from '../api/contracts'

/** What an archive nobody set gets (the server's default too). */
const NAME_SETTINGS_DEFAULT: NameSettings = { patronymics: true }

/**
 * Settings → Names, the same for every member of the archive: «Patronymics» on (the default)
 * puts the Patronymic field in the Add and Edit forms and lets tree cards show it. Read once per
 * archive; Settings writes through here so the forms and the tree follow at once. The archive
 * comes from the API client's workspace store, read at each call, not from the auth store: the
 * lazy views import this store, and importing `useAuthStore` here split the auth store out of
 * the entry into a chunk of its own, one more request at startup (Rei r1 on #276).
 */
export const useNameSettingsStore = defineStore('nameSettings', () => {
  const shown = ref<NameSettings>({ ...NAME_SETTINGS_DEFAULT })
  const loadedFor = ref<string | null>(null)
  let loading: Promise<void> | null = null
  let loadingFor: string | null = null

  const scope = {
    get value(): string {
      return String(workspaceStore.activeWorkspaceId ?? workspaceStore.defaultWorkspaceId ?? '')
    },
  }

  /** Loads the switches once per member and archive; the defaults stand in on failure. */
  function ensure(): Promise<void> {
    const key = scope.value
    if (loadedFor.value === key) return Promise.resolve()
    if (loading && loadingFor === key) return loading
    loadingFor = key
    // A new archive starts from the defaults, not the last archive's switches.
    shown.value = { ...NAME_SETTINGS_DEFAULT }
    loading = api
      .nameSettings()
      .then((answer) => {
        if (scope.value !== key) return
        shown.value = { ...NAME_SETTINGS_DEFAULT, ...answer }
        loadedFor.value = key
      })
      .catch(() => undefined)
      .finally(() => {
        if (loadingFor === key) loading = null
      })
    return loading
  }

  /** Settings' read: the server's answer, kept for the forms and the tree too. */
  async function read(signal?: AbortSignal): Promise<NameSettings> {
    const key = scope.value
    const answer = await api.nameSettings({ signal })
    if (scope.value === key) {
      shown.value = { ...NAME_SETTINGS_DEFAULT, ...answer }
      loadedFor.value = key
    }
    return answer
  }

  /** Settings' write: saves one switch and keeps what the server answers. */
  async function write(key: keyof NameSettings, on: boolean): Promise<NameSettings> {
    const archive = scope.value
    const answer = await api.updateNameSettings({ [key]: on })
    if (scope.value === archive) {
      shown.value = { ...NAME_SETTINGS_DEFAULT, ...answer }
      loadedFor.value = archive
    }
    return answer
  }

  return {
    /** The archive asks for and shows patronymics. */
    patronymics: computed(() => shown.value.patronymics),
    ensure,
    read,
    write,
  }
})
