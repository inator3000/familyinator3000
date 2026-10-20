<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NIcon } from 'naive-ui'
import { CloudDownloadOutline, CloudUploadOutline } from '@vicons/ionicons5'
import { useMessage } from 'naive-ui'
import {
  AccountSettingsCard,
  CreateTokenModal,
  GenerateInviteModal,
  InlineNotice,
  InviteList,
  InviteRevealModal,
  PageCard,
  PageHeader,
  PageShell,
  PasswordChangeButton,
  RevokeInviteModal,
  RevokeTokenModal,
  SectionHeader,
  SoftButton,
  TokenList,
  TokenRevealModal,
  requestFailureMessage,
  useInviteManager,
  usePasswordChange,
  useTokenManager,
  type TokenCreatePayload,
} from '@inator/ui-kit'
import { kit, transport } from '../../api/client'
import ExportGedcomDialog from '../../components/imports/ExportGedcomDialog.vue'
import TreeViewFields from '../../components/TreeViewFields.vue'
import { useAuthStore } from '../../stores/auth'
import { useTreeSettingsStore } from '../../stores/treeSettings'

const auth = useAuthStore()
const treeSettings = useTreeSettingsStore()
const message = useMessage()
const exportOpen = ref(false)
const baseUrl = window.location.origin

const tokenManager = useTokenManager({
  ...kit.tokens,
  // The dialog asks for the current password (require-current-password);
  // the backend refuses a token without it.
  create: (payload, context) => {
    if (payload.currentPassword === undefined) throw new Error('Enter your current password')
    return kit.tokens.create(payload, context)
  },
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
const {
  tokens,
  loading: tokensLoading,
  loadError: tokensError,
  createOpen: tokenCreateOpen,
  creating: tokenCreateLoading,
  reveal: tokenReveal,
  revokeTarget: tokenRevoking,
  revoking: tokenRevokeLoading,
} = tokenManager

const inviteManager = useInviteManager({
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
const {
  invites,
  loading: invitesLoading,
  loadError: invitesError,
  createOpen: inviteCreateOpen,
  creating: inviteCreateLoading,
  reveal: inviteReveal,
  revokeTarget: inviteRevoking,
  revoking: inviteRevokeLoading,
} = inviteManager

// The kit owns POST /auth/password: it signs out every other browser session.
// API tokens survive unless the user ticks the dialog's "Also revoke all API
// tokens" (backend kit >= 0.16 honours it).
const passwordChange = usePasswordChange({ api: transport })

async function createToken(payload: TokenCreatePayload) {
  const result = await tokenManager.create(payload)
  if (result.status === 'failed') {
    message.error(tokenManager.createError.value || 'Token creation failed')
  } else if (result.status === 'applied' && result.refresh.status === 'failed') {
    message.warning('Token created, but the token list could not be refreshed.')
  }
}

async function revokeToken() {
  const result = await tokenManager.revoke()
  if (result.status === 'failed') {
    message.error(tokenManager.revokeError.value || 'Token revocation failed')
  } else if (result.status === 'applied') {
    message.success('Token revoked')
    if (result.refresh.status === 'failed') {
      message.warning('Token revoked, but the token list could not be refreshed.')
    }
  }
}

async function createInvite(payload: { note: string; expiresIn: string }) {
  const result = await inviteManager.create(payload)
  if (result.status === 'failed') {
    message.error(inviteManager.createError.value || 'Invite generation failed')
  } else if (result.status === 'applied' && result.refresh.status === 'failed') {
    message.warning('Invite generated, but the invite list could not be refreshed.')
  }
}

async function revokeInvite() {
  const result = await inviteManager.revoke()
  if (result.status === 'failed') {
    message.error(inviteManager.revokeError.value || 'Invite revocation failed')
  } else if (result.status === 'applied') {
    message.success('Invite revoked')
    if (result.refresh.status === 'failed') {
      message.warning('Invite revoked, but the invite list could not be refreshed.')
    }
  }
}

onMounted(() => void treeSettings.ensure())
onMounted(() => {
  void tokenManager.load()
  void inviteManager.load()
})
</script>

<template>
  <PageShell :padding-bottom="80">
    <PageHeader title="Settings" />
    <AccountSettingsCard
      :username="auth.user?.username || 'Account'"
      :secondary="auth.user?.email || ''"
      :avatar-src="auth.user?.avatar_url || ''"
    >
      <template #actions>
        <PasswordChangeButton
          :manager="passwordChange"
          :username="auth.user?.username"
          offer-token-revocation
          @changed="
            ({ revokedApiTokens }) =>
              message.success(
                revokedApiTokens
                  ? 'Password changed. Other devices were signed out and API tokens revoked.'
                  : 'Password changed. Other devices were signed out.',
              )
          "
        />
      </template>
    </AccountSettingsCard>

    <PageCard>
      <SectionHeader title="Tree" />
      <p class="settings-data__text">
        How the tree opens on every device you sign in on; the View button on the tree changes the
        same settings.
      </p>
      <div class="settings-tree"><TreeViewFields /></div>
    </PageCard>

    <PageCard>
      <SectionHeader title="Data" />
      <p class="settings-data__text">
        Move the archive to and from other family tree programs as GEDCOM.
      </p>
      <div class="settings-data">
        <SoftButton v-if="auth.canWrite" to="/import">
          <template #icon><n-icon :component="CloudUploadOutline" /></template>Import GEDCOM
        </SoftButton>
        <SoftButton @click="exportOpen = true">
          <template #icon><n-icon :component="CloudDownloadOutline" /></template>Export GEDCOM
        </SoftButton>
      </div>
    </PageCard>
    <ExportGedcomDialog v-model:show="exportOpen" />

    <TokenList
      :tokens="tokens"
      :loading="tokensLoading"
      @create="tokenManager.openCreate"
      @revoke="tokenManager.openRevoke"
    />

    <InviteList
      :invites="invites"
      :loading="invitesLoading"
      :base-url="baseUrl"
      @generate="inviteManager.openCreate"
      @revoke="inviteManager.openRevoke"
      @copy-code="() => message.success('Invite code copied')"
      @copy-link="() => message.success('Invite link copied')"
    />

    <InlineNotice v-if="tokensError" tone="error">
      {{ tokensError }}
      <template #action>
        <SoftButton size="tiny" :disabled="tokensLoading" @click="tokenManager.load">
          Retry
        </SoftButton>
      </template>
    </InlineNotice>

    <InlineNotice v-if="invitesError" tone="error">
      {{ invitesError }}
      <template #action>
        <SoftButton size="tiny" :disabled="invitesLoading" @click="inviteManager.load">
          Retry
        </SoftButton>
      </template>
    </InlineNotice>

    <CreateTokenModal
      v-if="tokenCreateOpen"
      require-current-password
      :loading="tokenCreateLoading"
      @close="tokenManager.closeCreate"
      @submit="createToken"
    />

    <TokenRevealModal
      v-if="tokenReveal"
      :token="tokenReveal.token"
      :meta="tokenReveal.meta"
      @close="tokenManager.closeReveal"
    />

    <RevokeTokenModal
      v-if="tokenRevoking"
      :token="tokenRevoking"
      :loading="tokenRevokeLoading"
      @close="tokenManager.closeRevoke"
      @confirm="revokeToken"
    />

    <GenerateInviteModal
      v-if="inviteCreateOpen"
      :loading="inviteCreateLoading"
      default-expiry="30d"
      @close="inviteManager.closeCreate"
      @submit="createInvite"
    />

    <InviteRevealModal
      v-if="inviteReveal"
      :code="inviteReveal.code"
      :meta="inviteReveal.meta"
      :base-url="baseUrl"
      @close="inviteManager.closeReveal"
    />

    <RevokeInviteModal
      v-if="inviteRevoking"
      :invite="inviteRevoking"
      :loading="inviteRevokeLoading"
      @close="inviteManager.closeRevoke"
      @confirm="revokeInvite"
    />
  </PageShell>
</template>

<style scoped>
.settings-data__text {
  margin: 4px 0 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.settings-tree {
  max-width: 520px;
  margin-top: 14px;
}
.settings-data {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}
</style>
