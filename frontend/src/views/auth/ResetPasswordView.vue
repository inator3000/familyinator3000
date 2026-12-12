<script setup lang="ts">
import { ResetPasswordPage } from '@inator3000/ui-kit/v2'
import FamilyBackdrop from '../../components/auth/FamilyBackdrop.vue'
import { kit } from '../../api/client'
</script>

<template>
  <!-- The link an admin's Reset password gives: /reset-password?code=… -->
  <ResetPasswordPage logo-name="Family" :reset-password="kit.resetPassword">
    <template #background><FamilyBackdrop /></template>
  </ResetPasswordPage>
</template>
