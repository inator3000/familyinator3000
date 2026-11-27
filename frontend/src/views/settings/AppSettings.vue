<script setup lang="ts">
import { useRouter } from 'vue-router'
import {
  SettingsAccountPage,
  SettingsDialog,
  SettingsInvitesPage,
  SettingsPreferencesPage,
  SettingsSessionsPage,
  SettingsTokensPage,
  icons,
  requestFailureMessage,
  settingsSections,
  useInviteManager,
  usePasswordChange,
  useToast,
  useTokenManager,
  type SettingsDialogSection,
} from '@inator/ui-kit/v2'
import { kit, transport } from '../../api/client'
import { useAuthStore } from '../../stores/auth'
import ArchiveSettings from './ArchiveSettings.vue'

// Settings as the kit's dialog over the page, each page one flat URL
// (/settings/<key>) in the kit's groups: Account (Account, Preferences: how
// dates and times are written, kept on the account; API tokens, Invites),
// Security (Sessions: where the account is signed in) and Workspace (Archive:
// name forms, research suggestions, upcoming dates and the GEDCOM export, the
// archive's own settings). Family has no workspace management, no instance
// admin and no notifications, so no General, Members, Users, Registration or
// Notifications.
const auth = useAuthStore()
const router = useRouter()
const toast = useToast()
const origin = window.location.origin

const sections: SettingsDialogSection[] = [
  settingsSections.account,
  settingsSections.preferences,
  settingsSections.tokens,
  settingsSections.invites,
  settingsSections.sessions,
  {
    key: 'archive',
    label: 'Archive',
    group: 'workspace',
    icon: icons.archive,
    keywords: [
      'name forms',
      'patronymic',
      'surname',
      'research',
      'suggestions',
      'upcoming',
      'birthdays',
      'anniversaries',
      'export',
      'gedcom',
    ],
  },
]

// ── Account ────────────────────────────────────────────────────────────
// The kit owns POST /auth/password: it signs out every other browser session.
// API tokens survive unless the user ticks "Also revoke all API tokens".
const passwordChange = usePasswordChange({ api: transport })

function passwordChanged({ revokedApiTokens }: { revokedApiTokens: boolean }) {
  toast.success(
    revokedApiTokens
      ? 'Password changed. Other devices were signed out and API tokens revoked.'
      : 'Password changed. Other devices were signed out.',
  )
}

// ── Sessions (backend-kit /auth/sessions) ─────────────────────────────
// This device signed itself out: the server already ended the session and
// expired its cookie; the app forgets its tokens and opens sign-in.
async function signedOut() {
  await auth.logout()
  await router.push('/login')
}

// ── API tokens and invites: the kit's pages say a failed load, create or revoke.
const tokens = useTokenManager({
  ...kit.tokens,
  errorMessage: (error, operation) =>
    requestFailureMessage(
      error,
      operation === 'load'
        ? 'Failed to load API tokens'
        : operation === 'create'
          ? 'Token creation failed'
          : 'Token revocation failed',
    ),
})
const invites = useInviteManager({
  ...kit.invites,
  errorMessage: (error, operation) =>
    requestFailureMessage(
      error,
      operation === 'load'
        ? 'Failed to load invite codes'
        : operation === 'create'
          ? 'Invite generation failed'
          : 'Invite revocation failed',
    ),
})
</script>

<template>
  <SettingsDialog :sections="sections" searchable>
    <template #default="{ section }">
      <SettingsAccountPage
        v-if="section === 'account'"
        :user="{ name: auth.user?.username ?? '', email: auth.user?.email ?? undefined }"
        :password="passwordChange"
        :avatar-url="auth.user?.avatar_url ?? null"
        :preferences="false"
        @password-changed="passwordChanged"
      />
      <SettingsPreferencesPage v-else-if="section === 'preferences'" />
      <SettingsTokensPage v-else-if="section === 'tokens'" :manager="tokens" :base-url="origin" />
      <SettingsInvitesPage
        v-else-if="section === 'invites'"
        :manager="invites"
        :base-url="origin"
      />
      <SettingsSessionsPage
        v-else-if="section === 'sessions'"
        :routes="kit.sessions"
        @signed-out="signedOut"
      />
      <ArchiveSettings v-else-if="section === 'archive'" />
    </template>
  </SettingsDialog>
</template>
