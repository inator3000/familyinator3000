<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  ArchiveOutline,
  GitNetworkOutline,
  ImagesOutline,
  LocationOutline,
  MapOutline,
  PeopleOutline,
  TimeOutline,
} from '@vicons/ionicons5'
import { AppScaffold, InlineNotice, menuItem, navIcons, PageRouterView } from '@inator/ui-kit/v2'
import { createInatorTheme } from '@inator/ui-kit'
import { NConfigProvider, darkTheme } from 'naive-ui'
import '@inator/ui-kit/style/core.css'
import { searchSources } from './lib/globalSearch'
import { archiveReadOnlyText } from './lib/imports'
import { useArchiveImportStore } from './stores/archiveImport'
import { useAuthStore } from './stores/auth'
import AppSettings from './views/settings/AppSettings.vue'

const route = useRoute()
const auth = useAuthStore()

const isPublic = computed(() => !!route.meta.public)

// While an import or undo runs the archive is read-only: every page says so.
const archive = useArchiveImportStore()
const signedIn = computed(() => auth.isAuthenticated && !isPublic.value)
watch(
  [signedIn, () => route.path],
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
  menuItem('Tree', '/tree', GitNetworkOutline, tab),
  menuItem('Timeline', '/timeline', TimeOutline),
  menuItem('People', '/people', PeopleOutline, tab),
  menuItem('Places', '/places', LocationOutline),
  menuItem('Map', '/map', MapOutline),
  menuItem('Photos', '/photos', ImagesOutline, tab),
  menuItem('Sources', '/sources', ArchiveOutline),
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
const account = computed(() => (auth.user ? { name: auth.user.username || 'Account' } : undefined))
const brandColors = {
  primary: '#8b9ef7',
  primaryHover: '#a5b4fa',
  primaryPressed: '#6f82e6',
}
// FloatingPanel and the custom couple profile still use naive components.
const themeOverrides = createInatorTheme(brandColors)
</script>

<template>
  <NConfigProvider :theme="darkTheme" :theme-overrides="themeOverrides">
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
      phone-tabs
      phone-tabs-more="always"
      phone-tabs-style="floating"
      brand-name="Family"
      :brand-colors="brandColors"
    >
      <template #public><router-view /></template>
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
    </AppScaffold>
  </NConfigProvider>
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
