<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Button,
  DeleteWorkspaceDialog,
  InlineNotice,
  Loading,
  SettingsGeneralPage,
  SettingsGroup,
  SettingsRow,
  requestFailureMessage,
  switchWorkspace,
  useAvatarUpload,
  useToast,
  workspaceAvatarPath,
} from '@inator3000/ui-kit/v2'
import { kit, transport } from '../../api/client'
import type { WorkspaceDetail } from '../../api/contracts'
import { DEMO_UPLOADS_OFF, DEMO_WORKSPACES_OFF, isDemo } from '../../lib/demo'
import { contentsSummary } from '../../lib/workspaces'
import { useAuthStore } from '../../stores/auth'

// Settings → Workspace → General: the archive's picture and name, what it holds, leaving
// it and (for its owners) deleting it, on backend-kit's workspace routes. The archive's
// own settings (name forms, research, upcoming dates, the GEDCOM export) stay on Archive.
const props = defineProps<{ id: string }>()
const auth = useAuthStore()
const router = useRouter()
const toast = useToast()

const detail = ref<WorkspaceDetail | null>(null)
const loadError = ref('')
const owner = computed(() => detail.value?.role === 'owner')
const summary = computed(() => (detail.value ? contentsSummary(detail.value.contents) : ''))
const workspace = computed(() => ({ id: props.id, name: detail.value?.name ?? '' }))

async function load() {
  const id = props.id
  loadError.value = ''
  try {
    const answer = await kit.workspaces.detail<WorkspaceDetail>(id)
    if (id === props.id) detail.value = answer
  } catch (error) {
    if (id === props.id)
      loadError.value = requestFailureMessage(error, 'The workspace could not be loaded')
  }
}
watch(
  () => props.id,
  () => {
    detail.value = null
    void load()
  },
  { immediate: true },
)

// Its picture (backend-kit workspace avatars): owners and editors change it,
// nobody in a public demo (uploads are off there).
const canChangePicture = computed(
  () => !isDemo.value && (detail.value?.role === 'owner' || detail.value?.role === 'editor'),
)
const pictureUrl = computed(
  () => auth.user?.workspaces?.find((one) => String(one.id) === props.id)?.avatar ?? null,
)
const picture = useAvatarUpload({
  api: transport,
  path: () => workspaceAvatarPath(props.id),
  onChange: () => void auth.refreshMe(),
})
function pictureChanged(url: string | null) {
  toast.success(url ? 'Picture saved' : 'Picture removed')
}

async function rename(name: string) {
  const saved = await kit.workspaces.rename(props.id, name)
  if (detail.value) detail.value = { ...detail.value, name: saved.name }
  await auth.refreshMe()
}

// A public demo keeps its one shared account in every archive, and every archive.
const DEMO_KEEPS = "The demo's archives stay; its data is reset on a schedule."
const leaveReason = computed(() =>
  isDemo.value
    ? DEMO_KEEPS
    : detail.value?.leave_blocked === 'personal'
      ? 'Your personal archive is always yours.'
      : 'You are the only owner. Make another member an owner first.',
)
const deleteReason = computed(() => {
  if (isDemo.value) return DEMO_KEEPS
  switch (detail.value?.delete_blocked) {
    case 'personal':
      return 'Your personal archive cannot be deleted.'
    default:
      return `Deletes ${summary.value} for every member. This can’t be undone.`
  }
})
const leaveConsequences = computed(() => [
  `API tokens that act in ${detail.value?.name ?? 'it'} stop working.`,
])

/** Out of the archive in use: the app starts over in the account's own. */
async function gone() {
  await auth.refreshMe()
  const next = auth.user?.default_workspace_id ?? auth.user?.workspaces[0]?.id
  if (next) await switchWorkspace(router, auth.setActiveWorkspace, String(next))
  else await router.replace('/settings/account')
}

async function leave() {
  const me = detail.value?.members.find((one) => one.you)
  if (!me) return
  await kit.workspaces.removeMember(props.id, me.user_id)
  await gone()
}

const deleting = ref(false)
const removeTyped = (typed: string) => kit.workspaces.remove(props.id, typed)
</script>

<template>
  <InlineNotice v-if="loadError && !detail" tone="error">
    {{ loadError }}
    <template #actions>
      <Button size="small" @click="load">Try again</Button>
    </template>
  </InlineNotice>
  <Loading v-else-if="!detail" label="Loading the workspace" />
  <template v-else>
    <SettingsGeneralPage
      :workspace="workspace"
      :rename="rename"
      :leave="leave"
      :can-rename="owner && !isDemo"
      :can-leave="!isDemo && !detail.leave_blocked"
      :reasons="{
        rename: isDemo ? DEMO_WORKSPACES_OFF : 'The workspace’s owners rename it.',
        leave: leaveReason,
        avatar: isDemo ? DEMO_UPLOADS_OFF : 'The workspace’s owners and editors change it.',
      }"
      :leave-consequences="leaveConsequences"
      :avatar="picture"
      :avatar-url="pictureUrl"
      :can-change-avatar="canChangePicture"
      @avatar-changed="pictureChanged"
    >
      <template #groups>
        <SettingsGroup title="Contents">
          <SettingsRow anchor="contents" label="In this archive">
            <template #meta>{{ summary }}</template>
          </SettingsRow>
        </SettingsGroup>
      </template>
      <!-- Its owners delete it; the demo's owner reads why it stays. -->
      <template v-if="owner" #danger>
        <SettingsRow anchor="delete-workspace" label="Delete workspace" :description="deleteReason">
          <Button
            size="small"
            variant="quiet"
            tone="danger"
            :disabled="isDemo || !!detail.delete_blocked"
            @click="deleting = true"
          >
            Delete workspace
          </Button>
        </SettingsRow>
      </template>
    </SettingsGeneralPage>
    <DeleteWorkspaceDialog
      v-if="!isDemo && !detail.delete_blocked"
      v-model:show="deleting"
      :name="detail.name"
      :summary="summary"
      :remove="removeTyped"
      export-hint
      @deleted="gone"
    />
  </template>
</template>
