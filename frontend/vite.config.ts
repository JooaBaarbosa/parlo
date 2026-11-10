import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { configDefaults } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    css: false,
    // e2e/ holds Playwright specs, run by `npx playwright test`.
    exclude: [...configDefaults.exclude, 'e2e/**'],
  },
})
