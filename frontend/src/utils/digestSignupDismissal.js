// How long the digest page's email signup stays hidden, and where that is
// remembered. Stored as the time it may next show (ms since the epoch), so a
// change to either period only affects hides recorded after it.
//
// Subscribing hides it for longer than dismissing: a subscriber has no use for
// it until they might have unsubscribed or switched address, while "not now"
// is worth asking again a season later.
export const DIGEST_SIGNUP_HIDDEN_KEY = 'digest_signup_hidden_until';

export const SUBSCRIBED_HIDE_MONTHS = 12;
export const DISMISSED_HIDE_MONTHS = 3;

function addMonths(now, months) {
  const until = new Date(now);
  until.setMonth(until.getMonth() + months);
  return until.getTime();
}

/** Whether the signup is hidden at `now`. Unreadable storage reads as shown. */
export function isDigestSignupHidden(now = Date.now()) {
  try {
    const until = Number(localStorage.getItem(DIGEST_SIGNUP_HIDDEN_KEY));
    return Number.isFinite(until) && until > now;
  } catch {
    return false;
  }
}

/** Hide the signup for `months` from `now`. Storage failures are ignored: it just shows again next visit. */
export function hideDigestSignup(months, now = Date.now()) {
  try {
    localStorage.setItem(DIGEST_SIGNUP_HIDDEN_KEY, String(addMonths(now, months)));
  } catch {
    // Private browsing or quota: nothing to remember it in.
  }
}
