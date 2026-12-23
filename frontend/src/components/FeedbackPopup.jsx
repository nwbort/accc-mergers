import { useState, useEffect, useCallback } from 'react';
import { CloseIcon } from '../icons';
import { Link } from 'react-router';
import { FEATURE_EVENTS, pingFeatureEvent } from '../utils/trackEvent';

// Set to false to hide the popup entirely (e.g. between feedback campaigns).
const ENABLED = false;

// Set to false to suppress the popup on mobile screens (< 768px).
const SHOW_ON_MOBILE = true;

// Bump this string to resurface the popup for everyone who dismissed a previous campaign.
const CAMPAIGN = 'v5-redesign';
const STORAGE_KEY = `feedback_dismissed_${CAMPAIGN}`;
// How long the site must have been open before the popup appears. App mounts
// once per page load, so this counts time on the site, not on one page.
const SHOW_DELAY_MS = 3 * 60_000;

// Where "Something else" lands: the feedback form, its message already begun,
// so the note arrives labelled as being about the redesign.
const OTHER_LINK = `/feedback?message=${encodeURIComponent('About the new design: ')}`;

// How long the thank-you stays up after a one-tap vote.
const THANKS_MS = 4_000;

const CHOICE = 'press-morph rounded-full px-3 h-10 text-sm font-semibold';
const TONAL = 'bg-secondary-container text-on-secondary-container hover:bg-[#d3d7db]'; // on-secondary-container #4d5256 at 8% over secondary-container #dfe3e7

const readDismissed = () => {
  try {
    return Boolean(localStorage.getItem(STORAGE_KEY));
  } catch {
    return false;
  }
};

const markDismissed = () => {
  try {
    localStorage.setItem(STORAGE_KEY, '1');
  } catch {
    // Restricted storage (e.g. strict privacy mode): dismissal just won't survive a reload.
  }
};

function FeedbackPopup({ enabled = ENABLED } = {}) {
  const [isVisible, setIsVisible] = useState(false);
  const [voted, setVoted] = useState(false);

  useEffect(() => {
    const isMobile = window.innerWidth < 768;
    if (!enabled || (!SHOW_ON_MOBILE && isMobile) || readDismissed()) return;
    const timer = setTimeout(() => setIsVisible(true), SHOW_DELAY_MS);
    return () => clearTimeout(timer);
  }, [enabled]);

  useEffect(() => {
    if (!voted) return;
    const timer = setTimeout(() => setIsVisible(false), THANKS_MS);
    return () => clearTimeout(timer);
  }, [voted]);

  const hide = useCallback(() => {
    markDismissed();
    setIsVisible(false);
  }, []);

  const dismiss = useCallback(() => {
    if (!voted) pingFeatureEvent(FEATURE_EVENTS.FEEDBACK_POPUP_DISMISSED);
    hide();
  }, [hide, voted]);

  // A vote is a bare count (POST /event), so it needs no form or Turnstile.
  const vote = useCallback((event) => {
    pingFeatureEvent(event);
    markDismissed();
    setVoted(true);
  }, []);

  const clickThrough = useCallback(() => {
    pingFeatureEvent(FEATURE_EVENTS.FEEDBACK_POPUP_CLICKED);
    hide();
  }, [hide]);

  if (!isVisible) return null;

  return (
    <div
      role="dialog"
      aria-label="Feedback on the new design"
      className="fixed bottom-[calc(var(--bottom-bar,0px)+1rem)] right-4 z-50 w-80 rounded-3xl bg-surface-container-low shadow-elevated overflow-hidden animate-slide-up"
    >
      <div className="flex items-center justify-between px-5 pt-4 pb-1">
        <h3 className="text-sm font-semibold text-gray-800">
          {voted ? 'Thanks!' : 'What do you think of the new look?'}
        </h3>
        <button
          onClick={dismiss}
          aria-label="Dismiss"
          className="inline-flex h-8 w-8 -mr-2 items-center justify-center rounded-full text-gray-600 hover:bg-gray-900/[0.08] transition-colors"
        >
          <CloseIcon className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="px-5 pb-4 pt-2">
        {voted ? (
          <p className="text-sm text-gray-600" role="status">
            Noted. If you'd like to say more,{' '}
            <Link to={OTHER_LINK} onClick={clickThrough} className="font-semibold text-primary underline">
              tell me why
            </Link>
            .
          </p>
        ) : (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => vote(FEATURE_EVENTS.DESIGN_LOVE)}
              className={`${CHOICE} flex-1 bg-primary text-white hover:bg-primary-dark`}
            >
              Love it
            </button>
            <button
              type="button"
              onClick={() => vote(FEATURE_EVENTS.DESIGN_HATE)}
              className={`${CHOICE} flex-1 ${TONAL}`}
            >
              Hate it
            </button>
            <Link
              to={OTHER_LINK}
              onClick={clickThrough}
              className={`${CHOICE} inline-flex flex-1 items-center justify-center whitespace-nowrap ${TONAL}`}
            >
              Other…
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}

export default FeedbackPopup;
