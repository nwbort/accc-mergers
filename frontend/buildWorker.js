// Runs the build's two side jobs on their own threads, while Vite is busy with
// the main bundle: rendering the pages prerender.js draws from their real
// components, and building the browser-notification service worker.
//
// Neither needs anything from the main bundle, but each used to wait for it,
// and loading the renderer (some 300 modules through Vite's dev server) was the
// slowest thing left in the build after the bundle itself. Overlapping them on
// the main thread gains nothing, since all three are CPU-bound; a thread each
// does. They hand back strings and prerender.js / vite.config.js write them
// once the bundle is out, because Vite empties dist/ part-way through.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';

const JOBS = { renderComponents, buildServiceWorker };

/**
 * Start a job on its own thread.
 *
 * @param {keyof typeof JOBS} job
 * @param {object} options - passed to the job; must be structured-cloneable
 * @returns {{ result: () => Promise<any>, cancel: () => void }} `result()`
 *   rejects if the job threw or its thread died. `cancel()` is for a build that
 *   failed before anything wanted the result.
 */
export function startJob(job, options) {
  const worker = new Worker(new URL(import.meta.url), { workerData: { job, options } });
  const done = new Promise((resolve, reject) => {
    worker.once('message', resolve);
    worker.once('error', reject);
    worker.once('exit', (code) => reject(new Error(`${job} thread exited with code ${code}`)));
  });
  // A failure before result() is called is reported by result(), not as an
  // unhandled rejection that takes the build down.
  done.catch(() => {});
  // Unref once settled, and don't ref again after that, so a handle left open
  // inside the thread can't keep a finished build's process alive.
  let settled = false;
  done.finally(() => {
    settled = true;
    worker.unref();
  }).catch(() => {});
  // Never the reason a failed build hangs around.
  worker.unref();
  return {
    result: () => {
      if (!settled) worker.ref();
      return done;
    },
    cancel: () => {
      worker.terminate();
    },
  };
}

/**
 * Loads src/prerender/renderStatic.jsx through a throwaway Vite SSR server
 * (this is a plain Node module and can't import JSX) and renders everything it
 * has: the footer and navbar for every page's chrome, the pages drawn from
 * their own components, and the top of the dashboard.
 *
 * Each piece fails on its own, with a warning, and leaves the rest standing.
 *
 * @param {{ root: string, dataDir: string }} options
 */
async function renderComponents({ root, dataDir }) {
  const { createServer } = await import('vite');
  const { default: react } = await import('@vitejs/plugin-react');
  const server = await createServer({
    root,
    configFile: false,
    logLevel: 'error',
    appType: 'custom',
    plugins: [react()],
    server: { middlewareMode: true, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true, include: [] },
    // CommonJS, so Node's own loader can't give the pages its named
    // exports (Helmet, HelmetProvider); let Vite transform it instead.
    ssr: { noExternal: ['react-helmet-async'] },
  });
  try {
    const mod = await server.ssrLoadModule('/src/prerender/renderStatic.jsx');
    const warnings = [];
    const attempt = (render, fallback, describe) => {
      try {
        return render();
      } catch (err) {
        warnings.push(describe(err.message));
        return fallback;
      }
    };
    const readData = (file) => JSON.parse(readFileSync(join(dataDir, file), 'utf8'));
    const pageData = (file) =>
      attempt(() => readData(file), null, (msg) => `${file} unreadable (${msg}), its page keeps its plain body`);
    const dataFiles = {
      '/commentary': ['commentary', 'commentary.json'],
      '/faq': ['faq', 'faq.json'],
    };
    const pages = {};
    for (const path of mod.COMPONENT_ROUTES) {
      let routeProps = {};
      if (path in dataFiles) {
        const [prop, file] = dataFiles[path];
        const data = pageData(file);
        if (!data) {
          pages[path] = null;
          continue;
        }
        routeProps = { [prop]: data };
      }
      pages[path] = attempt(
        () => mod.renderStaticRoute(path, routeProps),
        null,
        (msg) => `rendering ${path} from its component failed (${msg}), using plain body`,
      );
    }
    return {
      footer: attempt(mod.renderFooter, '', (msg) => `could not render the footer (${msg}); pages go without it`),
      navbars: attempt(mod.renderNavbars, null, (msg) => `could not render the navbar (${msg}); pages carry only its brand`),
      home: attempt(
        () => mod.renderHome(readData('stats.json')),
        '',
        (msg) => `homepage dashboard not rendered (${msg}); it keeps only its links`,
      ),
      pages,
      warnings,
    };
  } finally {
    await server.close();
  }
}

/**
 * Builds src/push/sw.js as one classic script and returns its code.
 */
async function buildServiceWorker() {
  const { build } = await import('vite');
  const [{ output }] = await build({
    configFile: false,
    logLevel: 'warn',
    publicDir: false,
    build: {
      write: false,
      lib: {
        entry: fileURLToPath(new URL('./src/push/sw.js', import.meta.url)),
        formats: ['iife'],
        name: 'mergersFyiServiceWorker',
        fileName: () => 'sw.js',
      },
    },
  });
  return output[0].code;
}

if (!isMainThread && workerData?.job in JOBS) {
  parentPort.postMessage(await JOBS[workerData.job](workerData.options));
}
