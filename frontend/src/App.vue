<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AppScaffold, createInatorTheme, InlineNotice, menuItem, navIcons } from '@inator/ui-kit'
import '@inator/ui-kit/style/core.css'
import { useAuthStore } from './stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const isPublic = computed(() => !!route.meta.public)
// Tree, People and Import join the menu with their pages.
const menuOptions = [menuItem('Home', '/', navIcons.home)]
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
