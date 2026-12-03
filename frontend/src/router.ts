import { createRouter, createWebHistory } from 'vue-router'
import {
  installInatorRouterLifecycle,
  installModalRoutes,
  modalRoute,
  NotFoundPage,
  firstQueryValue,
} from '@inator/ui-kit/v2'
import { useAuthStore } from './stores/auth'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      component: () => import('./views/auth/LoginView.vue'),
      meta: { title: 'Sign in', public: true },
    },
    {
      path: '/register',
      component: () => import('./views/auth/RegisterView.vue'),
      meta: { title: 'Create account', public: true },
    },
    // The link an admin's Reset password gives: /reset-password?code=…
    {
      path: '/reset-password',
      component: () => import('./views/auth/ResetPasswordView.vue'),
      meta: { title: 'Reset password', public: true },
    },
    {
      path: '/',
      component: () => import('./views/dashboard/DashboardView.vue'),
      meta: { title: 'Dashboard', requiresAuth: true },
    },
    {
      path: '/people',
      component: () => import('./views/people/PeopleView.vue'),
      meta: { title: 'People', requiresAuth: true },
    },
    {
      path: '/people/:id([0-9a-fA-F-]{36})',
      component: () => import('./views/people/PersonView.vue'),
      meta: { title: 'Person', requiresAuth: true },
    },
    {
      // The person page's first address, kept for good: bookmarks, the merged-record redirect's
      // old links and links in old messages land on /people/<id> with their query and hash.
      path: '/person/:id([0-9a-fA-F-]{36})',
      redirect: (to) => ({ path: `/people/${to.params.id}`, query: to.query, hash: to.hash }),
    },
    {
      path: '/sources',
      component: () => import('./views/sources/SourcesView.vue'),
      meta: { title: 'Sources', requiresAuth: true },
    },
    {
      path: '/sources/:id([0-9a-fA-F-]{36})',
      component: () => import('./views/sources/SourceView.vue'),
      meta: { title: 'Source', requiresAuth: true },
    },
    {
      path: '/places',
      component: () => import('./views/places/PlacesView.vue'),
      meta: { title: 'Places', requiresAuth: true },
    },
    {
      path: '/places/:id([0-9a-fA-F-]{36})',
      component: () => import('./views/places/PlaceView.vue'),
      meta: { title: 'Place', requiresAuth: true },
    },
    {
      path: '/events/:id([0-9a-fA-F-]{36})',
      component: () => import('./views/events/EventView.vue'),
      meta: { title: 'Event', requiresAuth: true },
    },
    {
      path: '/map',
      component: () => import('./views/map/MapView.vue'),
      meta: { title: 'Map', requiresAuth: true },
    },
    {
      path: '/photos',
      component: () => import('./views/photos/PhotosView.vue'),
      meta: { title: 'Photos', requiresAuth: true },
    },
    {
      path: '/timeline',
      component: () => import('./views/timeline/TimelineView.vue'),
      meta: { title: 'Timeline', requiresAuth: true },
    },
    {
      path: '/tree',
      component: () => import('./views/tree/TreeView.vue'),
      meta: { title: 'Tree', requiresAuth: true },
    },
    {
      // The import is a popup on People now; old links open it there.
      path: '/import',
      redirect: { path: '/people', query: { import: '1' } },
    },
    // Settings is a dialog over the page the user is on (App.vue's AppSettings),
    // each section at /settings/<key>; opened from no page (a link, a reload,
    // the old /settings) it stands over the Dashboard.
    modalRoute('/settings/:rest(.*)*', {
      fallback: '/',
      meta: { title: 'Settings', requiresAuth: true },
    }),
    // A workspace invite's link: a dialog over the page (App.vue's
    // JoinWorkspaceRoute); opened from no page it stands over the Dashboard.
    modalRoute('/join/:code', {
      name: 'join',
      fallback: '/',
      meta: { title: 'Join a workspace', requiresAuth: true },
    }),
    {
      path: '/:pathMatch(.*)*',
      component: NotFoundPage,
      meta: { title: 'Not found', requiresAuth: true },
    },
  ],
})

// Before the app mounts, so a reload on /settings/... is seen as the dialog's.
installModalRoutes(router)

installInatorRouterLifecycle({
  router,
  bootstrap: () => useAuthStore().bootstrap(),
  isAuthenticated: () => useAuthStore().isAuthenticated,
  appTitle: 'Familyinator3000',
})

// A link that names an archive (`?workspace=<id>`, as each notification does: a
// member may get them from several archives) opens in it, whichever archive the
// tab was in. Only once the navigation is confirmed, as switchWorkspace does:
// the open page's leave question is asked once. The page then mounts in the
// new archive, and a query-only replace leaves the address with only the page.
router.afterEach((to, _from, failure) => {
  if (failure || !('workspace' in to.query)) return
  const id = firstQueryValue(to.query.workspace)
  const auth = useAuthStore()
  if (id && auth.user?.workspaces.some((one) => String(one.id) === id)) {
    auth.setActiveWorkspace(id)
  }
  const { workspace: _named, ...query } = to.query
  void router.replace({ path: to.path, query, hash: to.hash })
})
