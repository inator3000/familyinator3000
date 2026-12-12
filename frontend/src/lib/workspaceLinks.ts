import type { Router } from 'vue-router'
import { firstQueryValue } from '@inator3000/ui-kit/v2'

/** What the links need of the signed-in account (the auth store). */
export interface WorkspaceLinkAccount {
  user: { workspaces: { id: string | number }[] } | null
  setActiveWorkspace: (id: string) => void
}

/**
 * A link that names an archive (`?workspace=<id>`, as each notification does: a
 * member may get them from several archives) opens in it, whichever archive the
 * tab was in. Only once the navigation is confirmed, as switchWorkspace does:
 * the open page's leave question is asked once. The page then mounts in the
 * new archive, and a query-only replace leaves the address with only the page.
 * An archive the account is not in only loses the query.
 */
export function installWorkspaceLinks(router: Router, account: () => WorkspaceLinkAccount): void {
  router.afterEach((to, _from, failure) => {
    if (failure || !('workspace' in to.query)) return
    const id = firstQueryValue(to.query.workspace)
    const auth = account()
    if (id && auth.user?.workspaces.some((one) => String(one.id) === id)) {
      auth.setActiveWorkspace(id)
    }
    const { workspace: _named, ...query } = to.query
    void router.replace({ path: to.path, query, hash: to.hash })
  })
}
