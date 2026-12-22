<script setup lang="ts">
import { SignUpPage } from '@inator3000/ui-kit/v2'
import FamilyBackdrop from '../../components/auth/FamilyBackdrop.vue'
import { kit } from '../../api/client'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
</script>

<template>
  <SignUpPage
    logo-name="Family"
    description="Start your family tree."
    :register="
      (details) =>
        auth.register({
          username: details.username,
          password: details.password,
          // An invite, the first account's setup code, or none (open registration).
          invite_code: details.invite || undefined,
          email: details.email || undefined,
        })
    "
    :session-error="auth.sessionError"
    invite-placeholder="FAMILY-XXXX-XXXX-XXXX"
    invite-hint="Paste the invite code from this instance's admin."
    :registration="kit.registration"
  >
    <template #background><FamilyBackdrop /></template>
  </SignUpPage>
</template>
