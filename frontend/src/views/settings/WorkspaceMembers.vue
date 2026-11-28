<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  SettingsGroupAction,
  SettingsHeadParts,
  SettingsMembersPage,
  WorkspaceInviteDialog,
  workspaceMemberRoutes,
} from '@inator/ui-kit/v2'
import { kit } from '../../api/client'
import { ROLE_HINTS } from '../../lib/workspaces'

// Settings → Workspace → Members: the kit's list on backend-kit's routes (roles, removing,
// leaving; the server says which row may do what) and, for the archive's owners,
// "+ Invite member", a link shown once.
const props = defineProps<{ id: string; name: string; owner: boolean }>()
const routes = computed(() => workspaceMemberRoutes(kit.workspaces, props.id))
const inviting = ref(false)
</script>

<template>
  <SettingsMembersPage :routes="routes" :workspace-name="name" avatars />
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
