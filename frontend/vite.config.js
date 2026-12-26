import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
// `vite build --mode prototype` builds ONLY the Memory City prototype
// (prototype.html -> dist-prototype/) so a static host never serves the
// backend-dependent app at "/". The default build is unchanged.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  // two pages at once (backend/ta66_demo.py): each keeps a cache of its own
  ...(process.env.VITE_CACHE_DIR && { cacheDir: process.env.VITE_CACHE_DIR }),
  ...(mode === 'tutor-demo' && {
    build: {
      outDir: 'dist-tutor-demo',
      rollupOptions: { input: fileURLToPath(new URL('./tutor-demo.html', import.meta.url)) },
    },
  }),
  ...(mode === 'prototype' && {
    build: {
      outDir: 'dist-prototype',
      rollupOptions: { input: fileURLToPath(new URL('./prototype.html', import.meta.url)) },
    },
  }),
  test: {
    environment: 'node',   // the interpreter is pure; nothing here needs a DOM
    include: ['src/**/*.test.js'],
  },
}))
