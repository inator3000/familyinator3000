import { defineConfig } from 'vitepress'
import { HEAD_SCRIPT } from './theme/examples'

// The docs site: `npm run docs:build` writes static files to .vitepress/dist.
// It is served from the root of its own host (base "/"), https://family.inator3000.app.
export default defineConfig({
  title: 'Familyinator 3000',
  description:
    'A self-hosted family history app for people, relationships, events, places, sources and photos.',
  lang: 'en-US',
  base: '/',
  appearance: 'dark',
  lastUpdated: false,
  // gedcom-extensions.md: the old address GEDCOM files exported before name; a stub for the repository only.
  srcExclude: ['README.md', 'gedcom-extensions.md', '**/node_modules/**'],
  head: [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: '/logo.svg' }],
    ['meta', { name: 'theme-color', content: '#1c1d20' }],
    // The Examples switch's stored family, on <html> before the first paint (theme/examples.ts).
    ['script', {}, HEAD_SCRIPT],
  ],
  themeConfig: {
    logo: { src: '/logo.svg', alt: '' },
    siteTitle: 'Familyinator 3000',
    search: { provider: 'local' },
    outline: { level: [2, 3] },
    nav: [
      { text: 'Install', link: '/install/requirements', activeMatch: '^/install/' },
      { text: 'Guides', link: '/guides/people-and-names', activeMatch: '^/guides/' },
      { text: 'Administration', link: '/administration/accounts', activeMatch: '^/administration/' },
      { text: 'Reference', link: '/reference/configuration', activeMatch: '^/reference/' },
      { text: 'Demo', link: 'https://demo.family.inator3000.app' },
    ],
    sidebar: [
      {
        text: 'Overview',
        items: [
          { text: 'Overview', link: '/overview' },
          { text: 'Try the demo', link: '/demo' },
        ],
      },
      {
        text: 'Install',
        items: [
          { text: 'Requirements', link: '/install/requirements' },
          { text: 'Quick start (setup script)', link: '/install/quick-start' },
          { text: 'Docker Compose', link: '/install/docker-compose' },
          { text: 'Reverse proxy', link: '/install/reverse-proxy' },
          { text: 'Sign-in and single sign-on', link: '/install/sign-in' },
          { text: 'Photos and storage', link: '/install/storage' },
          { text: 'Backup and restore', link: '/install/backup-and-restore' },
          { text: 'Upgrading', link: '/install/upgrading' },
          { text: 'Troubleshooting', link: '/install/troubleshooting' },
        ],
      },
      {
        text: 'Guides',
        items: [
          { text: 'People and names', link: '/guides/people-and-names' },
          { text: 'Families and relations', link: '/guides/families' },
          { text: 'Events and dates', link: '/guides/events-and-dates' },
          { text: 'Places and the map', link: '/guides/places' },
          { text: 'Sources and citations', link: '/guides/sources' },
          { text: 'Photos and documents', link: '/guides/photos' },
          { text: 'The tree', link: '/guides/tree' },
          { text: 'Timeline and upcoming dates', link: '/guides/timeline' },
          { text: 'Close family and notifications', link: '/guides/close-family' },
          { text: 'Research suggestions', link: '/guides/research' },
          { text: 'Workspaces and members', link: '/guides/workspaces' },
        ],
      },
      {
        text: 'Import and export',
        items: [
          { text: 'Import a GEDCOM file', link: '/guides/import-gedcom' },
          { text: 'Export', link: '/guides/export' },
        ],
      },
      {
        text: 'Administration',
        items: [
          { text: 'Accounts and invites', link: '/administration/accounts' },
          { text: 'Instance settings', link: '/administration/instance' },
          { text: 'API tokens', link: '/administration/api-tokens' },
          { text: 'Running a public demo', link: '/administration/public-demo' },
        ],
      },
      {
        text: 'Reference',
        collapsed: true,
        items: [
          { text: 'Configuration', link: '/reference/configuration' },
          { text: 'API', link: '/reference/api' },
          { text: 'GEDCOM extensions', link: '/reference/gedcom-extensions' },
          { text: 'Development', link: '/reference/development' },
          { text: 'FAQ', link: '/reference/faq' },
        ],
      },
    ],
    socialLinks: [{ icon: 'github', link: 'https://github.com/inator3000/familyinator3000' }],
    footer: {
      message:
        'Released under the AGPL-3.0 licence. Source, releases and changelog on <a href="https://github.com/inator3000/familyinator3000">GitHub</a>.',
    },
  },
})
