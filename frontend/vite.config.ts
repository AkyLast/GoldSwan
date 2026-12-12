/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { TEST_TIMEOUT } from './src/test/timeouts'

export default defineConfig({
  plugins: [react()],
  build: {
    assetsInlineLimit: (file) => (file.endsWith('.webp') ? false : undefined),
  },
  // O front usa caminhos relativos (/api/...); o Vite repassa ao back (docs/API.md).
  server: {
    port: 5173,
    proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false } },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    include: ['src/**/*.test.{ts,tsx}'],
    passWithNoTests: true,
    restoreMocks: true,
    // Folga para máquina ocupada; os valores ficam em src/test/timeouts.ts.
    testTimeout: TEST_TIMEOUT,
    hookTimeout: TEST_TIMEOUT,
  },
})
