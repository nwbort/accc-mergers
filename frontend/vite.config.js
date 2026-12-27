/// <reference types="vitest" />
import { writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { startJob } from './buildWorker.js'
import prerenderMergers from './prerender.js'

// Builds the browser-notification service worker (src/push/sw.js) to
// dist/sw.js. On its own and as one classic script, not as an entry of the
// main build: a service worker needs a fixed URL, and Firefox can't load one
// that imports chunks. Built on its own thread alongside the site
// (buildWorker.js) and written once the site is out, since Vite empties dist/.
function serviceWorker() {
  let outDir
  let written
  let job
  return {
    name: 'service-worker',
    apply: 'build',
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir)
    },
    buildStart() {
      written = false
      job = startJob('buildServiceWorker')
    },
    writeBundle() {
      written = true
    },
    async closeBundle() {
      // As in prerender.js: a build that failed is closed too.
      if (!written) {
        job?.cancel()
        return
      }
      writeFileSync(join(outDir, 'sw.js'), await job.result())
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), prerenderMergers(), serviceWorker()],
  build: {
    // Not Vite's default `assets`. Until 16 Dec 2026 _headers served
    // /assets/* immutable for a year, which Pages also stamped on the
    // index.html it answers for a chunk it doesn't have, so the redesign
    // deploy's chunk URLs are cached as HTML at edges and in browsers until
    // late 2027 (see public/_headers). A new directory gives every file a URL
    // nothing has cached. Don't move back to `assets` before 2028.
    assetsDir: 'static',
    rollupOptions: {
      output: {
        // Function form, matching on node_modules paths. The object form
        // names only each package's entry, so shared dependencies (the JSX
        // runtime, react-dom/client, scheduler) landed wherever Rollup first
        // met them: the JSX runtime in the chart chunk, which every page then
        // preloaded, and react-dom/client in the per-deploy main chunk.
        manualChunks(id) {
          if (!id.includes('/node_modules/')) return undefined
          if (/\/node_modules\/(react|react-dom|scheduler|react-router)\//.test(id)) return 'react-vendor'
          if (/\/node_modules\/(chart\.js|react-chartjs-2|@kurkle)\//.test(id)) return 'chart'
          if (/\/node_modules\/date-fns\//.test(id)) return 'date'
          return undefined
        },
      }
    }
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.js'],
    css: false,
    // Node 25+ ships its own global localStorage, which without
    // --localstorage-file is undefined and shadows jsdom's. Turn it off so
    // the tests see jsdom's storage, as the browser would.
    execArgv: ['--no-experimental-webstorage'],
    // material-color-utilities 0.4.0 ships one extensionless relative import,
    // which Node's ESM loader refuses; bundling it through Vite resolves it.
    // Only the theme test reads it (src/theme/), never the app.
    server: { deps: { inline: ['@material/material-color-utilities'] } },
  },
})
