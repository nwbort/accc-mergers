import { useState, useCallback, useEffect, Suspense } from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import Navbar from './components/Navbar';
import Footer from './components/Footer';
import ErrorBoundary from './components/ErrorBoundary';
import LazyOverlay from './components/LazyOverlay';
import FeedbackPopup from './components/FeedbackPopup';
import LoadingSpinner from './components/LoadingSpinner';
import { TrackingProvider } from './context/TrackingContext';
import { PushProvider } from './context/PushContext';
import { useKeyboardShortcuts } from './hooks/useKeyboardShortcuts';
import { useBackgroundRefresh } from './hooks/useBackgroundRefresh';
import ScrollToTop from './components/ScrollToTop';
import { CommandPalette, KeyboardShortcutsHelp, preloadOverlays } from './overlays';
import { ROUTES, routeFor } from './routes';
import { markAppSettled } from './utils/appMount';

// Fetch the overlays once the first page's chunk is in and the browser is idle
// (Safari has no requestIdleCallback).
function preloadOverlaysWhenIdle() {
  const whenIdle = window.requestIdleCallback ?? ((run) => setTimeout(run, 1000));
  routeFor(window.location.pathname).page.load().then(
    () => whenIdle(() => preloadOverlays()),
    () => {}, // the page reports its own failure
  );
}

function AppContent() {
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const toggleShortcuts = useCallback(() => setShowShortcuts(prev => !prev), []);
  const togglePalette = useCallback(() => setShowCommandPalette(prev => !prev), []);
  const openPalette = useCallback(() => setShowCommandPalette(true), []);

  useKeyboardShortcuts({ onToggleHelp: toggleShortcuts, onTogglePalette: togglePalette });
  useEffect(markAppSettled, []);
  useEffect(preloadOverlaysWhenIdle, []);
  useBackgroundRefresh();

  return (
    <>
      <ScrollToTop />
      <div className="min-h-screen gradient-mesh flex flex-col pb-[var(--bottom-bar,0px)]">
        <Navbar onOpenSearch={openPalette} />
        <main id="main-content" className="flex-grow pt-16">
          <Suspense fallback={<LoadingSpinner />}>
          <Routes>
            {/* Each page loads its own chunk on demand: see routes.js. */}
            {ROUTES.map(({ path, page: { Component } }) => (
              <Route key={path} path={path} element={<Component />} />
            ))}
          </Routes>
          </Suspense>
        </main>
        <Footer />
      </div>
      <LazyOverlay
        overlay={KeyboardShortcutsHelp}
        isOpen={showShortcuts}
        onClose={() => setShowShortcuts(false)}
      />
      <LazyOverlay
        overlay={CommandPalette}
        isOpen={showCommandPalette}
        onClose={() => setShowCommandPalette(false)}
      />
      <FeedbackPopup />
    </>
  );
}

function App() {
  return (
    <HelmetProvider>
      <Router>
        <TrackingProvider>
        <PushProvider>
        <ErrorBoundary>
          <AppContent />
        </ErrorBoundary>
        </PushProvider>
        </TrackingProvider>
      </Router>
    </HelmetProvider>
  );
}

export default App;
