<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  SettingsGroupAction,
  SettingsHeadParts,
  type SettingsMember,
  SettingsMembersPage,
  WorkspaceInviteDialog,
  workspaceMemberRoutes,
} from '@inator3000/ui-kit/v2'
import { kit } from '../../api/client'
import { ROLE_HINTS } from '../../lib/workspaces'
import { useAuthStore } from '../../stores/auth'

// Settings → Workspace → Members: the kit's list on backend-kit's routes (roles, removing,
// leaving; the server says which row may do what) and, for the archive's owners,
// "+ Invite member", a link shown once.
const props = defineProps<{ id: string; name: string; owner: boolean }>()
const routes = computed(() => workspaceMemberRoutes(kit.workspaces, props.id))
const inviting = ref(false)
const auth = useAuthStore()

// An owner who makes themselves an editor or a viewer (another owner stays) loses the
// invite action and Member invites now, not at the next sign-in: the account is read again.
function changed(members: SettingsMember[]) {
  if (props.owner && members.some((one) => one.you && one.role !== 'owner')) void auth.refreshMe()
}
</script>

<template>
  <!-- Remounted when ownership changes: every row's actions are read again. -->
  <SettingsMembersPage
    :key="String(owner)"
    :routes="routes"
    :workspace-name="name"
    avatars
    @changed="changed"
  />
  <template v-if="owner">
    <SettingsHeadParts>
      <template #actions>
        <SettingsGroupAction @click="inviting = true">+ Invite member</SettingsGroupAction>
      </template>
    </SettingsHeadParts>
    <WorkspaceInviteDialog
      v-model:show="inviting"
      :workspace-name="name"
      :create="(input) => kit.workspaces.createInvite(id, input)"
      :role-hints="ROLE_HINTS"
    />
  </template>
</template>
