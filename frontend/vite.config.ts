import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'
import { inatorBundleBudget, inatorPushServiceWorker } from '@inator/ui-kit/vite'
import tooling from '../.ci/frontend-tooling.json'

// The shared ui-kit is intentionally one cached application-shell chunk; the
// limit is the ci-kit bundle budget's, read from the one place it is written.
const MAX_JS_CHUNK_BYTES = tooling.bundle_budget.budgets.largest_initial_chunk_bytes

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
    chunkSizeWarningLimit: MAX_JS_CHUNK_BYTES / 1000,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            // ui-kit 0.9.0 ships a module per file: the kit and naive-ui
            // modules the first page loads statically go into one chunk
            // each; what only a lazy view uses stays with that view. The kit
            // stylesheet stays in the entry's one CSS file.
            initialGroup(
              'ui-kit-shell',
              /node_modules[\\/]@inator[\\/]ui-kit[\\/](?!.*\.css$)/,
              60,
            ),
            initialGroup('naive-ui-shell', /node_modules[\\/]naive-ui[\\/]/, 50),
            // Only the icons the first page draws; a lazy view's icons go with that view.
            initialGroup('icons', /node_modules[\\/]@vicons[\\/]/, 40),
            { name: 'dates', test: /node_modules[\\/]date-fns[\\/]/, priority: 40 },
            { name: 'lodash', test: /node_modules[\\/]lodash-es[\\/]/, priority: 40 },
            // Leaflet and its clustering load only with the Map page: without this group
            // the catch-all `vendor` below pulled them into the initial load.
            {
              name: 'leaflet',
              test: /node_modules[\\/]leaflet(\.markercluster)?[\\/]/,
              priority: 45,
            },
            // naive-ui, the UI kit and the icons stay out of `vendor`: grouped there, every
            // naive component a lazy view imports joined the initial load; the
            // shell groups above take only what the first page loads statically.
            {
              name: 'vendor',
              test: /node_modules[\\/](?!naive-ui[\\/]|@inator[\\/]ui-kit[\\/]|@vicons[\\/])/,
              priority: 10,
            },
          ],
        },
      },
    },
  },
})
