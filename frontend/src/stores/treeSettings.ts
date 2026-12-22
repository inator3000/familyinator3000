import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { TreeMode, TreeSettings } from '../api/contracts'
import { useAuthStore } from './auth'

/** What a member without saved settings gets (the server's defaults too). */
const TREE_SETTINGS_DEFAULT: TreeSettings = {
  mode: 'direct',
  newer_on_top: true,
  family_sides: true,
  ancestors: null,
  descendants: null,
  card_fields: ['patronymic'],
  avatar_size: 'small',
  card_style: 'side',
  minimap: true,
  generation_labels: true,
  relation_language: 'en',
}

/** A setting an older server leaves out reads as its default. */
const withDefaults = (answer: Partial<TreeSettings>): TreeSettings => ({
  ...TREE_SETTINGS_DEFAULT,
  ...answer,
})

/** The most generations a limit can be; past it the limit is "All" (null). */
export const MAX_GENERATIONS = 8

export const TREE_MODES: { value: TreeMode; label: string; description: string }[] = [
  {
    value: 'direct',
    label: 'Direct',
    description:
      'Direct ancestors and descendants: parents, grandparents, children, grandchildren.',
  },
  {
    value: 'direct_siblings',
    label: 'Siblings',
    description: 'The direct line with brothers and sisters, the ancestors’ ones too.',
  },
  {
    value: 'blood',
    label: 'Blood',
    description: 'Blood relatives: cousins, nephews and nieces, great-aunts’ lines.',
  },
  {
    value: 'all',
    label: 'All',
    description: 'All relatives: partners’ families, in-laws and step relatives.',
  },
]

/**
 * The member's tree view in the current archive, kept on the server so the phone and
 * the desktop agree. A change shows at once and is saved; if the save fails the view goes
 * back to what the server has.
 */
export const useTreeSettingsStore = defineStore('treeSettings', () => {
  const auth = useAuthStore()
  const saved = ref<TreeSettings>({ ...TREE_SETTINGS_DEFAULT })
  const shown = ref<TreeSettings>({ ...TREE_SETTINGS_DEFAULT })
  const loadedFor = ref<string | null>(null)
  let loading: Promise<void> | null = null
  let loadingFor: string | null = null
  let writes = 0
  let queue: Promise<void> = Promise.resolve()

  const scope = computed(
    () =>
      `${auth.user?.id ?? ''}:${auth.activeWorkspaceId ?? auth.user?.default_workspace_id ?? ''}`,
  )

  /** Loads the settings once per member and archive; the defaults stand in on failure. */
  function ensure(): Promise<void> {
    const key = scope.value
    if (loadedFor.value === key) return Promise.resolve()
    if (loading && loadingFor === key) return loading
    loadingFor = key
    const writesBefore = writes
    loading = api
      .treeSettings()
      .then((answer) => {
        if (scope.value !== key) return
        saved.value = withDefaults(answer)
        // A change made while this was loading wins.
        if (writes === writesBefore) shown.value = { ...saved.value }
        loadedFor.value = key
      })
      .catch(() => {
        if (scope.value !== key) return
        if (writes === writesBefore) shown.value = { ...saved.value }
      })
      .finally(() => {
        if (loadingFor === key) loading = null
      })
    return loading
  }

  /** Loads the settings again, even when they were loaded: another device may have changed
   * them, and a tree request that leaves a limit out is answered from what the server keeps. */
  function refresh(): Promise<void> {
    if (loadedFor.value === scope.value) loadedFor.value = null
    return ensure()
  }

  /** Shows the change at once and saves it, one save after another so the server keeps the
   * last one; resolves false when the save failed. */
  function update(patch: Partial<TreeSettings>): Promise<boolean> {
    const key = scope.value
    // The archive the change was made in: by the time an earlier save has answered, another one
    // may be open.
    const member = auth.user?.id
    const archive = auth.activeWorkspaceId ?? auth.user?.default_workspace_id
    const mine = ++writes
    shown.value = { ...shown.value, ...patch }
    const save = queue.then(async () => {
      try {
        // Signed out, or in as someone else, meanwhile: it is not theirs to save.
        if (auth.user?.id !== member) return false
        const answer = await api.updateTreeSettings(
          patch,
          archive ? { headers: { 'X-Workspace-ID': String(archive) } } : {},
        )
        if (scope.value !== key) return true
        saved.value = withDefaults(answer)
        if (mine === writes) shown.value = { ...saved.value }
        return true
      } catch {
        if (scope.value === key && mine === writes) shown.value = { ...saved.value }
        return false
      }
    })
    queue = save.then(() => undefined)
    return save
  }

  /** Resolves when every save made so far has answered: what the server keeps by then is what a
   * request that leaves a setting out gets. */
  function settled(): Promise<void> {
    return queue
  }

  return {
    mode: computed(() => shown.value.mode),
    newerOnTop: computed(() => shown.value.newer_on_top),
    familySides: computed(() => shown.value.family_sides),
    /** The tree page's minimap (#41). */
    minimap: computed(() => shown.value.minimap),
    /** Generation labels at the tree's left edge (#42). */
    generationLabels: computed(() => shown.value.generation_labels),
    /** Generations of ancestors the tree shows; null is all of them. */
    ancestors: computed(() => shown.value.ancestors),
    /** Generations of descendants the tree shows; null is all of them. */
    descendants: computed(() => shown.value.descendants),
    /** What the tree page's cards show: the extra lines, the photo size and the style. */
    cardFields: computed(() => shown.value.card_fields),
    avatarSize: computed(() => shown.value.avatar_size),
    cardStyle: computed(() => shown.value.card_style),
    /** The language of the relation names on the tree page: cards, panel, path, export. */
    relationLanguage: computed(() => shown.value.relation_language),
    ensure,
    refresh,
    update,
    settled,
  }
})
