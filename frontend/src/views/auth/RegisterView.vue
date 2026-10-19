<script setup lang="ts">
import { SignUpPage } from '@inator/ui-kit'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
</script>

<template>
  <SignUpPage
    logo-name="Family"
    tagline="Start your family tree."
    :register="
      (details) =>
        auth.register({
          username: details.username,
          password: details.password,
          invite_code: details.invite,
          email: details.email || undefined,
        })
    "
    :session-error="auth.sessionError"
    invite-hint="Paste the invite code from this instance admin."
  />
</template>
