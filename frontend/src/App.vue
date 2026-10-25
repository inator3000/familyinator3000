<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArchiveOutline,
  GitNetworkOutline,
  ImagesOutline,
  LocationOutline,
  MapOutline,
  PeopleOutline,
  TimeOutline,
} from '@vicons/ionicons5'
import { AppScaffold, createInatorTheme, InlineNotice, menuItem, navIcons } from '@inator/ui-kit'
import '@inator/ui-kit/style/core.css'
import { useAuthStore } from './stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const isPublic = computed(() => !!route.meta.public)
const menuOptions = [
  menuItem('Dashboard', '/', navIcons.dashboard),
  menuItem('Tree', '/tree', GitNetworkOutline),
  menuItem('Timeline', '/timeline', TimeOutline),
  menuItem('People', '/people', PeopleOutline),
  menuItem('Places', '/places', LocationOutline),
  menuItem('Map', '/map', MapOutline),
  menuItem('Photos', '/photos', ImagesOutline),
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

const themeOverrides = createInatorTheme({
  primary: '#8b9ef7',
  primaryHover: '#a5b4fa',
  primaryPressed: '#6f82e6',
})

async function onMenuSelect(key: string) {
  await router.push(key)
}
</script>

<template>
  <AppScaffold
    :authenticated="auth.isAuthenticated"
    :public-page="isPublic"
    :menu-options="menuOptions"
    :menu-value="menuValue"
    :content-mode="contentMode"
    :bottom-menu-options="bottomMenuOptions"
    :sign-out="auth.logout"
    brand-name="Family"
    :theme-overrides="themeOverrides"
    @menu-select="onMenuSelect"
  >
    <template #public><router-view /></template>
    <InlineNotice v-if="auth.sessionError" class="app-session-notice" tone="warning">
      {{ auth.sessionError }}
    </InlineNotice>
    <router-view />
  </AppScaffold>
</template>

<style scoped>
.app-session-notice {
  margin: 16px;
}
</style>
