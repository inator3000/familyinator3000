import { readFileSync } from 'node:fs'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'
import { inatorBundleBudget, inatorPushServiceWorker } from '@inator3000/ui-kit/vite'
import tooling from '../.ci/frontend-tooling.json'

// The shared ui-kit is intentionally one cached application-shell chunk; the
// limit is the ci-kit bundle budget's, read from the one place it is written.
const MAX_JS_CHUNK_BYTES = tooling.bundle_budget.budgets.largest_initial_chunk_bytes

// The licence texts of what the bundle carries, served next to it. Vite lists each
// package's LICENSE; these texts have other names in their packages.
const LICENSES_FILE = 'third-party-licenses.md'
const MORE_LICENSES = {
  'leaflet.markercluster (MIT)': 'leaflet.markercluster/MIT-LICENCE.txt',
  'Inter, a font in @inator3000/ui-kit (OFL-1.1)':
    '@inator3000/ui-kit/src/assets/fonts/LICENSE-Inter.txt',
  'JetBrains Mono, a font in @inator3000/ui-kit (OFL-1.1)':
    '@inator3000/ui-kit/src/assets/fonts/LICENSE-JetBrainsMono.txt',
  'Lucide, the icons in @inator3000/ui-kit (ISC, some MIT)':
    '@inator3000/ui-kit/src/v2/icons/LICENSE-lucide.txt',
}

function moreLicenses(): Plugin {
  return {
    name: 'more-licenses',
    enforce: 'post',
    generateBundle: {
      order: 'post',
      handler(_options, bundle) {
        const file = bundle[LICENSES_FILE]
        if (file?.type !== 'asset') this.error(`${LICENSES_FILE} was not generated`)
        const texts = Object.entries(MORE_LICENSES).map(([title, path]) => {
          const text = readFileSync(new URL(`./node_modules/${path}`, import.meta.url), 'utf8')
          return `\n## ${title}\n\n${text.trim()}\n`
        })
        file.source = `${file.source}${texts.join('')}`
      },
    },
  }
}

function initialGroup(name: string, test: RegExp, priority: number) {
  return {
    name,
    test,
    priority,
    tags: ['$initial' as const],
    includeDependenciesRecursively: false,
  }
}

export default defineConfig({
  plugins: [
    vue(),
    tailwindcss(),
    inatorBundleBudget(tooling),
    // /sw.js: shows the Close family digest and dates pushed to this device.
    inatorPushServiceWorker({ icon: '/icon-192.png', defaultUrl: '/' }),
    moreLicenses(),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host: '0.0.0.0',
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    manifest: true,
    license: { fileName: LICENSES_FILE },
    chunkSizeWarningLimit: MAX_JS_CHUNK_BYTES / 1000,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            // ui-kit 0.9.0 ships a module per file: the kit modules the
            // first page loads statically go into one chunk; what only a
            // lazy view uses stays with that view. The kit
            // stylesheet stays in the entry's one CSS file.
            initialGroup(
              'ui-kit-shell',
              /node_modules[\\/]@inator3000[\\/]ui-kit[\\/](?!.*\.css$)/,
              60,
            ),
            // Leaflet and its clustering load only with the Map page: without this group
            // the catch-all `vendor` below pulled them into the initial load.
            {
              name: 'leaflet',
              test: /node_modules[\\/]leaflet(\.markercluster)?[\\/]/,
              priority: 45,
            },
            // The UI kit stays out of `vendor`: grouped there, every
            // kit component a lazy view imports joined the initial load; the
            // `ui-kit-shell` group above takes only what the first page loads statically.
            {
              name: 'vendor',
              test: /node_modules[\\/](?!@inator3000[\\/]ui-kit[\\/])/,
              priority: 10,
            },
          ],
        },
      },
    },
  },
})
