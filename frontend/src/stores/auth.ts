import { defineStore } from 'pinia'
import { computed } from 'vue'
import type { EntityId } from '@inator3000/ui-kit/api'
import { createAuthStoreController } from '@inator3000/ui-kit/api'
import {
  api,
  clearTokens,
  hasCredentials,
  kit,
  logoutSession,
  restoreSession,
  revokeAllSessions,
  setTokensFromResponse,
  workspaceStore,
  type User,
} from '../api/client'
import { images } from '../lib/media'

export const useAuthStore = defineStore('auth', () => {
  const auth = createAuthStoreController<User, EntityId>({
    loadUser: kit.me,
    hasCredentials,
    restoreSession,
    // Images fetched with this session's credentials go with it.
    clearCredentials: () => {
      clearTokens()
      images.clear()
    },
    logoutSession,
    revokeAllSessions,
    workspace: workspaceStore,
    messages: {
      restoreUnavailable: 'Couldn’t restore your session because the service is unavailable.',
      retryRejected: 'Your saved session is no longer valid. Sign in again.',
      authenticateUnavailable:
        'Sign-in succeeded, but the service couldn’t finish loading your session.',
      authenticateRejected:
        'Sign-in succeeded, but the new session could not be verified. Try again.',
      revokeUnavailable:
        'Couldn’t revoke your sessions because the service is unavailable. Try again.',
    },
  })

  async function login(username: string, password: string) {
    return auth.authenticate(() => api.login({ username, password }), setTokensFromResponse)
  }

  async function register(payload: {
    username: string
    password: string
    // An invite, the first account's setup code, or none (open registration).
    invite_code?: string
    email?: string
  }) {
    return auth.authenticate(() => api.register(payload), setTokensFromResponse, {
      authenticateUnavailable:
        'Your account was created, but the service couldn’t finish loading your session.',
      authenticateRejected:
        'Your account was created, but the new session could not be verified. Sign in.',
    })
  }

  // Owners and editors write; a viewer reads (the server's get_family_context).
  const canWrite = computed(() => {
    const id = auth.activeWorkspaceId.value ?? auth.user.value?.default_workspace_id
    const role = auth.user.value?.workspaces.find((workspace) => workspace.id === id)?.role
    return role === 'owner' || role === 'editor'
  })

  return {
    user: auth.user,
    canWrite,
    activeWorkspaceId: auth.activeWorkspaceId,
    ready: auth.ready,
    sessionError: auth.sessionError,
    isAuthenticated: auth.isAuthenticated,
    applyUser: auth.applyUser,
    setActiveWorkspace: auth.setActiveWorkspace,
    bootstrap: auth.bootstrap,
    retrySession: auth.retrySession,
    login,
    register,
    refreshMe: auth.refreshUser,
    logout: auth.logout,
    logoutEverywhere: auth.logoutEverywhere,
  }
})
