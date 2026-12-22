import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [vue()],
  test: {
    environment: 'happy-dom',
    maxWorkers: 2,
    setupFiles: ['tests/support/webLocks.ts'],
    include: ['tests/components/**/*.spec.ts', 'tests/unit/**/*.spec.ts'],
    restoreMocks: true,
    server: {
      deps: {
        inline: [/@inator3000\/ui-kit/],
      },
    },
  },
})
