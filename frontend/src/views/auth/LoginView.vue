<script setup lang="ts">
import { SignInPage } from '@inator/ui-kit/v2'
import FamilyBackdrop from '../../components/auth/FamilyBackdrop.vue'
import { hasCredentials, sso } from '../../api/client'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
</script>

<template>
  <SignInPage
    logo-name="Family"
    description="Your family tree is waiting."
    :login="(credentials) => auth.login(credentials.username, credentials.password)"
    :retry-session="auth.retrySession"
    :session-error="auth.sessionError"
    :has-credentials="hasCredentials"
    register-path="/register"
    :sso="sso"
  >
    <template #background><FamilyBackdrop /></template>
  </SignInPage>
</template>
