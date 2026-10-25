<script setup lang="ts">
import { SignInPage } from '@inator/ui-kit'
import FamilyBackdrop from '../../components/auth/FamilyBackdrop.vue'
import { hasCredentials } from '../../api/client'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
</script>

<template>
  <SignInPage
    logo-name="Family"
    tagline="Your family tree is waiting."
    :login="(credentials) => auth.login(credentials.username, credentials.password)"
    :retry-session="auth.retrySession"
    :session-error="auth.sessionError"
    :has-credentials="hasCredentials"
    register-path="/register"
  >
    <template #background><FamilyBackdrop /></template>
  </SignInPage>
</template>
