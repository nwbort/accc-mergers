import { Suspense, useState } from 'react';

/**
 * One of overlays.js's panels, not mounted (so not fetched) until it is first
 * opened. It then stays mounted while closed, as the panels expect: each
 * restores focus to its trigger when `isOpen` goes false.
 *
 * A chunk already in is rendered directly: React.lazy suspends for a moment on
 * its first render even then, and keys typed straight after Ctrl+K would go to
 * the page's shortcuts instead of the palette.
 */
function LazyOverlay({ overlay, isOpen, ...props }) {
  // Chosen once, on first open: a different component type would remount it.
  const [Component, setComponent] = useState(null);
  if (isOpen && !Component) setComponent(() => overlay.loaded() ?? overlay.Component);
  if (!Component) return null;
  return (
    <Suspense fallback={null}>
      <Component isOpen={isOpen} {...props} />
    </Suspense>
  );
}

export default LazyOverlay;
