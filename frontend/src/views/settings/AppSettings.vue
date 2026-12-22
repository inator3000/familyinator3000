<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  SettingsAccountPage,
  SettingsDialog,
  SettingsInvitesPage,
  SettingsMemberInvitesPage,
  SettingsPreferencesPage,
  SettingsRegistrationPage,
  SettingsRow,
  SettingsSessionsPage,
  SettingsTokensPage,
  SettingsUsersPage,
  icons,
  navIcons,
  newWorkspaceDialogOpen,
  requestFailureMessage,
  settingsSections,
  switchWorkspace,
  useAvatarUpload,
  useInviteManager,
  usePasswordChange,
  useToast,
  useTokenManager,
  type SettingsDialogSection,
} from '@inator3000/ui-kit/v2'
import { kit, sso, transport } from '../../api/client'
import DemoOff from '../../components/demo/DemoOff.vue'
import { DEMO_ACCOUNT_OFF, isDemo } from '../../lib/demo'
import { useAuthStore } from '../../stores/auth'
import { ROLE_HINTS } from '../../lib/workspaces'
import ArchiveSettings from './ArchiveSettings.vue'
import NotificationSettings from './NotificationSettings.vue'
import WorkspaceGeneral from './WorkspaceGeneral.vue'
import WorkspaceMembers from './WorkspaceMembers.vue'

// Settings as the kit's dialog over the page, each page one flat URL
// (/settings/<key>) in the kit's groups: Account (Account, Preferences: how
// dates and times are written, kept on the account; Notifications: devices,
// the open archive's Close family and Remind ahead, each event's channels,
// the time of the day's notices and quiet hours; API tokens, Invites),
// Security (Sessions: where the account is signed in) and Workspace (General:
// the archive's picture, name, contents, leaving and deleting it; Members and,
// for its owners, Member invites: backend-kit's workspace management; Archive:
// name forms, research suggestions, upcoming dates and the GEDCOM export, the
// archive's own settings). The Workspace heading switches archives and makes a
// new one.
const auth = useAuthStore()
const router = useRouter()
const toast = useToast()
const origin = window.location.origin

// The archives to switch between (the dialog's Workspace heading) and the one in use.
const workspaces = computed(() =>
  (auth.user?.workspaces ?? []).map((one) => ({
    id: String(one.id),
    name: one.name,
    avatar: one.avatar ?? null,
  })),
)
const activeId = computed(() =>
  String(auth.activeWorkspaceId ?? auth.user?.default_workspace_id ?? ''),
)
const active = computed(() =>
  auth.user?.workspaces?.find((one) => String(one.id) === activeId.value),
)
const owner = computed(() => active.value?.role === 'owner')

const sections = computed<SettingsDialogSection[]>(() => [
  settingsSections.account,
  settingsSections.preferences,
  {
    ...settingsSections.notifications,
    keywords: [
      ...(settingsSections.notifications.keywords ?? []),
      'close family',
      'birthdays',
      'anniversaries',
      'digest',
      'remind ahead',
      // Its line names the notices' zone and links to Preferences, where it changes.
      'time zone',
    ],
  },
  settingsSections.tokens,
  settingsSections.invites,
  settingsSections.sessions,
  settingsSections.general,
  settingsSections.members,
  ...(owner.value
    ? [
        {
          key: 'member-invites',
          label: 'Member invites',
          group: 'workspace',
          icon: navIcons.invites,
          keywords: ['invite', 'link', 'join'],
        } satisfies SettingsDialogSection,
      ]
    : []),
  {
    key: 'archive',
    label: 'Archive',
    group: 'workspace',
    icon: icons.archive,
    keywords: [
      'names',
      'name forms',
      'patronymic',
      'suffix',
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
  // Settings → Instance for an admin only (Users; Registration: who may
  // register and create invites, single sign-on, password sign-in); the
  // server refuses their routes to anyone else.
  ...(auth.user?.is_admin ? [settingsSections.users, settingsSections.registration] : []),
])

// Switched from the dialog's heading: the same Settings page opens again in the new archive.
function selectWorkspace(id: string | number) {
  void switchWorkspace(
    router,
    auth.setActiveWorkspace,
    String(id),
    router.currentRoute.value.fullPath,
  )
}
// The demo's workspaces are everyone's: nobody adds one there.
const workspaceActions = computed(() =>
  isDemo.value
    ? []
    : [
        {
          key: 'new',
          label: 'New workspace',
          icon: navIcons.add,
          onSelect: () => {
            newWorkspaceDialogOpen.value = true
          },
        },
      ],
)

// A public demo (FAMILY_DEMO=1): the shared account's own settings are off,
// each page saying so instead; the server refuses their routes too.
const DEMO_OFF: Record<string, string> = {
  notifications:
    "Notifications don't leave the demo: no push, ntfy or daily digest; notices stay in the bell.",
  tokens: 'API tokens are off in the demo.',
  invites: 'Invites are off in the demo: it has one shared account.',
  sessions: 'The demo account is shared, so its sign-ins are not listed here.',
  members: 'Members are off in the demo: it has one shared account.',
  'member-invites': 'Invites are off in the demo: it has one shared account.',
  users: "The instance's administration is off in the demo.",
  registration: "The instance's administration is off in the demo.",
}

// ── Account ────────────────────────────────────────────────────────────
// The kit owns POST /auth/password: it signs out every other browser session.
// API tokens survive unless the user ticks "Also revoke all API tokens"; an
// admin's Reset password in Users offers the same.
const passwordChange = usePasswordChange({ api: transport })

// The account's picture (backend-kit avatars): the server crops, re-encodes
// and strips it; the menu and the members lists read it from /auth/me again.
const avatar = useAvatarUpload({ api: transport, onChange: () => void auth.refreshMe() })
function avatarChanged(url: string | null) {
  toast.success(url ? 'Picture saved' : 'Picture removed')
}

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
  <SettingsDialog
    :sections="sections"
    searchable
    :workspaces="workspaces"
    :active-workspace="activeId"
    :workspace-actions="workspaceActions"
    @select-workspace="selectWorkspace"
  >
    <template #default="{ section }">
      <SettingsAccountPage
        v-if="section === 'account'"
        :user="{ name: auth.user?.username ?? '', email: auth.user?.email ?? undefined }"
        :password="isDemo ? undefined : passwordChange"
        :sso="isDemo ? undefined : sso"
        :avatar="isDemo ? undefined : avatar"
        :avatar-url="auth.user?.avatar ?? auth.user?.avatar_url ?? null"
        :preferences="false"
        @password-changed="passwordChanged"
        @avatar-changed="avatarChanged"
      >
        <template v-if="isDemo" #rows>
          <SettingsRow label="Shared demo account" :description="DEMO_ACCOUNT_OFF" />
        </template>
      </SettingsAccountPage>
      <DemoOff v-else-if="isDemo && DEMO_OFF[section]" :text="DEMO_OFF[section]!" />
      <SettingsPreferencesPage v-else-if="section === 'preferences'" />
      <NotificationSettings v-else-if="section === 'notifications'" />
      <SettingsTokensPage v-else-if="section === 'tokens'" :manager="tokens" :base-url="origin" />
      <SettingsInvitesPage
        v-else-if="section === 'invites'"
        :manager="invites"
        :base-url="origin"
        code-prefix="FAMILY"
        :settings="() => kit.inviteSettings()"
      />
      <SettingsSessionsPage
        v-else-if="section === 'sessions'"
        :routes="kit.sessions"
        @signed-out="signedOut"
      />
      <WorkspaceGeneral v-else-if="section === 'general'" :id="activeId" />
      <WorkspaceMembers
        v-else-if="section === 'members'"
        :id="activeId"
        :name="active?.name ?? ''"
        :owner="owner"
      />
      <SettingsMemberInvitesPage
        v-else-if="section === 'member-invites' && owner"
        :routes="kit.workspaces"
        :workspace-id="activeId"
        :workspace-name="active?.name ?? ''"
        :role-hints="ROLE_HINTS"
      />
      <ArchiveSettings v-else-if="section === 'archive'" />
      <SettingsUsersPage
        v-else-if="section === 'users' && auth.user?.is_admin"
        :routes="kit.admin"
        :current-user-id="auth.user?.id"
        :base-url="origin"
        reset-path="/reset-password"
        offer-token-revocation
      />
      <SettingsRegistrationPage
        v-else-if="section === 'registration' && auth.user?.is_admin"
        :routes="kit.admin"
        :sso="sso"
      />
    </template>
  </SettingsDialog>
</template>
