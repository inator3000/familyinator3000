import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { NameSettings } from '../api/contracts'
import { useAuthStore } from './auth'

/** What an archive nobody set gets (the server's default too). */
const NAME_SETTINGS_DEFAULT: NameSettings = { patronymics: true }

/**
 * Settings → Names, the same for every member of the archive: «Patronymics» on (the default)
 * puts the Patronymic field in the Add and Edit forms and lets tree cards show it. Read once per
 * archive; Settings writes through here so the forms and the tree follow at once.
 */
export const useNameSettingsStore = defineStore('nameSettings', () => {
  const auth = useAuthStore()
  const shown = ref<NameSettings>({ ...NAME_SETTINGS_DEFAULT })
  const loadedFor = ref<string | null>(null)
  let loading: Promise<void> | null = null
  let loadingFor: string | null = null

  const scope = computed(
    () =>
      `${auth.user?.id ?? ''}:${auth.activeWorkspaceId ?? auth.user?.default_workspace_id ?? ''}`,
  )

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
