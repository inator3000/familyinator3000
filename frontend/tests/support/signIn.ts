import type { User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'

const WORKSPACE = '019f0000-0000-7000-8000-0000000000w1'

/** The signed-in member with this role in their one workspace (an active pinia first). */
export function signInAs(role: 'owner' | 'editor' | 'viewer') {
  useAuthStore().applyUser({
    id: '019f0000-0000-7000-8000-00000000000a',
    username: 'jordan',
    email: null,
    avatar_url: null,
    locale: 'en',
    is_admin: false,
    workspaces: [{ id: WORKSPACE, kind: 'personal', name: 'Personal', role }],
    default_workspace_id: WORKSPACE,
  } as unknown as User)
}
