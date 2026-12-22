import { lazy } from 'react';

/**
 * A component in a chunk of its own: `Component` to render inside a
 * <Suspense>, `load` to fetch the chunk ahead of that, and `loaded` for the
 * component itself once the chunk is in (undefined until then).
 *
 * The chunk is loaded once whether `load` or React asks first. The promise is
 * tagged fulfilled as it settles, the way React tags the promises it tracks:
 * React reads that tag when main.jsx mounts (in a transition), so a page whose
 * chunk has already arrived renders on the first pass. Untagged, React only
 * learns of it a tick later and, in a real browser, paints the Suspense
 * fallback in between (a jsdom test doesn't show this; the tag's own test in
 * routes.test.jsx guards it, and it was checked in Chromium).
 */
export function lazyChunk(load) {
  let promise = null;
  let loaded;
  const loadOnce = () => {
    if (!promise) {
      const loading = load();
      promise = loading;
      loading.then(
        (mod) => {
          loading.status = 'fulfilled';
          loading.value = mod;
          loaded = mod?.default;
        },
        () => {
          promise = null; // let a later attempt retry a failed download
        },
      );
    }
    return promise;
  };
  return { Component: lazy(loadOnce), load: loadOnce, loaded: () => loaded };
}
