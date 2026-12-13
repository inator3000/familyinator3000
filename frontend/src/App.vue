<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AppScaffold,
  InlineNotice,
  JoinWorkspaceRoute,
  menuItem,
  NewWorkspaceDialog,
  navIcons,
  newWorkspaceDialogOpen,
  PageRouterView,
  provideAccountAvatars,
  switchWorkspace,
  useModalRoute,
} from '@inator3000/ui-kit/v2'
import '@inator3000/ui-kit/style/core.css'
import { kit } from './api/client'
import { searchSources } from './lib/globalSearch'
import { archiveReadOnlyText } from './lib/imports'
import { avatarImages } from './lib/media'
import { useArchiveImportStore } from './stores/archiveImport'
import { useAuthStore } from './stores/auth'
import AppBell from './components/AppBell.vue'
import DemoNotice from './components/demo/DemoNotice.vue'
import { isDemo, loadDemo } from './lib/demo'
import AppSettings from './views/settings/AppSettings.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// Account and workspace pictures (the account block, Settings, members) are served only
// with the API's credentials, which an <img src> cannot send: every AccountAvatar and
// WorkspaceAvatar loads them through the app's authed images, as photos do (a picture link on
// another site as it is).
provideAccountAvatars(avatarImages)

const isPublic = computed(() => !!route.meta.public)
// A public demo (FAMILY_DEMO=1) says so above the account; GET /demo tells.
onMounted(() => void loadDemo())

// While an import or undo runs the archive is read-only: every page says so.
const archive = useArchiveImportStore()
const signedIn = computed(() => auth.isAuthenticated && !isPublic.value)
watch(
  [signedIn, () => route.path, () => auth.activeWorkspaceId],
  ([yes]) => {
    if (yes) void archive.check()
    else archive.reset()
  },
  { immediate: true },
)
// On a phone the four marked ones are the tab bar's tabs; Timeline, Places,
// Map, Sources, the account, Settings and Sign out are in More.
const tab = { phoneTab: true }
const menuOptions = [
  menuItem('Dashboard', '/', navIcons.dashboard, tab),
  menuItem('Tree', '/tree', navIcons.tree, tab),
  menuItem('Timeline', '/timeline', navIcons.timeline),
  menuItem('People', '/people', navIcons.people, tab),
  menuItem('Places', '/places', navIcons.places),
  menuItem('Map', '/map', navIcons.map),
  menuItem('Photos', '/photos', navIcons.photos, tab),
  menuItem('Sources', '/sources', navIcons.sources),
]
// A person's page belongs to People; the tree and the map own the whole canvas.
const menuValue = computed(() => {
  if (route.path.startsWith('/tree')) return '/tree'
  if (route.path.startsWith('/people')) return '/people'
  if (route.path.startsWith('/sources')) return '/sources'
  if (route.path.startsWith('/places')) return '/places'
  return route.path
})
const contentMode = computed(() =>
  route.path === '/tree' || route.path === '/map' ? 'surface' : 'page',
)
const bottomMenuOptions = [
  menuItem('Settings', '/settings', navIcons.settings),
  menuItem('Sign out', '__logout', navIcons.logout),
]

// "/" or Ctrl K on any page, the magnifier in the phone bar: people, places
// and sources by name, then the sidebar's pages, Settings and two of its
// sections (Preferences, Sessions) that are no page of the sidebar.
const search = searchSources([
  ...menuOptions,
  menuItem('Preferences', '/settings/preferences', navIcons.preferences),
  menuItem('Sessions', '/settings/sessions', navIcons.sessions),
  bottomMenuOptions[0]!,
])
// The account block at the sidebar's foot (the phone's More): its menu holds
// Settings and Sign out.
const account = computed(() =>
  auth.user
    ? {
        name: auth.user.username || 'Account',
        // The uploaded picture; the account's picture link until it uploads one.
        avatar: auth.user.avatar ?? auth.user.avatar_url ?? null,
      }
    : undefined,
)
// The account block at the sidebar's foot: the user and the archives to switch between,
// each with its picture (backend-kit workspace avatars), the initial without one.
const workspaces = computed(() =>
  (auth.user?.workspaces ?? []).map((one) => ({
    id: String(one.id),
    name: one.name,
    avatar: one.avatar ?? null,
  })),
)
// Under the workspaces in the account menu; Settings → Workspace's switcher makes a new one.
const workspaceNav = [menuItem('Manage workspaces', '/settings/general', navIcons.workspaces)]
// Switching works in place: the page and Settings' screen load the new archive's data.
function selectWorkspace(id: string | number) {
  void switchWorkspace(router, auth.setActiveWorkspace, String(id))
}
async function openWorkspace(workspace: { id: string | number }) {
  await auth.refreshMe()
  return switchWorkspace(router, auth.setActiveWorkspace, String(workspace.id))
}
// An invite's link (/join/<code>) is a dialog over the page.
const joinModal = useModalRoute()
const joinCode = computed(() => (route.name === 'join' ? String(route.params.code ?? '') : ''))

const brandColors = {
  primary: '#8b9ef7',
  primaryHover: '#a5b4fa',
  primaryPressed: '#6f82e6',
}
</script>

<template>
  <AppScaffold
    :authenticated="auth.isAuthenticated"
    :public-page="isPublic"
    :nav="menuOptions"
    :current="menuValue"
    :content-mode="contentMode"
    :bottom-nav="bottomMenuOptions"
    :search="search"
    search-namespace="familyinator"
    search-placeholder="Search people, places, sources…"
    :sign-out="auth.logout"
    :account="account"
    :workspaces="workspaces"
    :active-workspace="auth.activeWorkspaceId ?? undefined"
    :workspace-nav="workspaceNav"
    @select-workspace="selectWorkspace"
    phone-tabs
    phone-tabs-more="always"
    phone-tabs-style="floating"
    brand-name="Family"
    :brand-colors="brandColors"
  >
    <template #public><router-view /></template>
    <template #actions><AppBell /></template>
    <!-- A public demo's line (FAMILY_DEMO=1) above the account: in the sidebar,
         on a phone at the top of More; nothing otherwise. -->
    <template v-if="isDemo" #notice="{ collapsed }"><DemoNotice :collapsed="collapsed" /></template>
    <InlineNotice v-if="auth.sessionError" class="app-session-notice" tone="warning">
      {{ auth.sessionError }}
    </InlineNotice>
    <!-- On the tree and the map the frame is a row that the page fills: the notice goes above
       it in a column there. -->
    <div class="app-content" :class="{ 'app-content--surface': contentMode === 'surface' }">
      <InlineNotice v-if="signedIn && archive.active" class="app-import-notice" tone="info">
        {{ archiveReadOnlyText(archive.job) }}
        <template v-if="archive.progressText"> · {{ archive.progressText }}</template>
      </InlineNotice>
      <PageRouterView />
    </div>
    <AppSettings />
    <!-- Settings → Workspace's switcher opens it over the dialog. -->
    <NewWorkspaceDialog
      v-model:show="newWorkspaceDialogOpen"
      :create="kit.workspaces.create"
      :open="openWorkspace"
      hint="You can rename it later. People, places and sources start empty."
    />
    <JoinWorkspaceRoute
      :code="joinCode"
      :routes="kit.workspaces"
      :workspaces="workspaces"
      :refresh="auth.refreshMe"
      :switch-to="(id) => switchWorkspace(router, auth.setActiveWorkspace, id)"
      @close="joinModal.close()"
    />
  </AppScaffold>
</template>

<style scoped>
.app-session-notice,
.app-import-notice {
  margin: 16px;
}
.app-content {
  min-width: 0;
}
.app-content--surface {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.app-content--surface > :last-child {
  flex: 1 1 auto;
  min-height: 0;
}
.app-content--surface > .app-import-notice {
  flex: none;
  margin: 12px 16px;
}
</style>
