import { useState, useEffect, useCallback } from 'react';
import { CloseIcon } from '../icons';
import { Link } from 'react-router';
import { FEATURE_EVENTS, pingFeatureEvent } from '../utils/trackEvent';

// Set to false to hide the popup entirely (e.g. between feedback campaigns).
const ENABLED = true;

// Set to false to suppress the popup on mobile screens (< 768px).
const SHOW_ON_MOBILE = false;

// Bump this string to resurface the popup for everyone who dismissed a previous campaign.
const CAMPAIGN = 'v5-redesign';
const STORAGE_KEY = `feedback_dismissed_${CAMPAIGN}`;
// How long the site must have been open before the popup appears. App mounts
// once per page load, so this counts time on the site, not on one page.
const SHOW_DELAY_MS = 30_000;

function FeedbackPopup() {
  const [isVisible, setIsVisible] = useState(false);

  useEffect(() => {
    const isMobile = window.innerWidth < 768;
    if (!ENABLED || (!SHOW_ON_MOBILE && isMobile) || localStorage.getItem(STORAGE_KEY)) return;
    const timer = setTimeout(() => setIsVisible(true), SHOW_DELAY_MS);
    return () => clearTimeout(timer);
  }, []);

  const hide = useCallback(() => {
    localStorage.setItem(STORAGE_KEY, '1');
    setIsVisible(false);
  }, []);

  const dismiss = useCallback(() => {
    pingFeatureEvent(FEATURE_EVENTS.FEEDBACK_POPUP_DISMISSED);
    hide();
  }, [hide]);

  const clickThrough = useCallback(() => {
    pingFeatureEvent(FEATURE_EVENTS.FEEDBACK_POPUP_CLICKED);
    hide();
  }, [hide]);

  if (!isVisible) return null;

  return (
    <div
      role="dialog"
      aria-label="Feedback on the new design"
      className="fixed bottom-[calc(var(--bottom-bar,0px)+1rem)] right-4 z-50 w-72 rounded-3xl bg-surface-container-low shadow-elevated overflow-hidden animate-slide-up"
    >
      <div className="flex items-center justify-between px-5 pt-4 pb-1">
        <h3 className="text-sm font-semibold text-gray-800">What do you think of the new look?</h3>
        <button
          onClick={dismiss}
          aria-label="Dismiss"
          className="inline-flex h-8 w-8 -mr-2 items-center justify-center rounded-full text-gray-600 hover:bg-gray-900/[0.08] transition-colors"
        >
          <CloseIcon className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="p-4 flex flex-col gap-3">
        <p className="text-sm text-gray-600">
          The site has a new design. Love it, hate it, or spotted something broken? I'd love to hear it.
        </p>
        <Link
          to="/feedback"
          onClick={clickThrough}
          className="press-morph inline-block w-full text-center rounded-full bg-primary px-4 py-2.5 text-sm font-semibold text-white hover:bg-primary-dark"
        >
          Share feedback
        </Link>
      </div>
    </div>
  );
}

export default FeedbackPopup;
