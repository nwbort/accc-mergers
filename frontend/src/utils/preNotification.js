/**
 * The vocabulary of a matter's pre-notification summary, as the pipeline
 * publishes it on each detail file (`pre_notification_summary`, written by
 * pre_notification_summary in scripts/generate/static_data/prenotification.py,
 * the only copy of the rule; the API publishes the same object).
 *
 * Pre-notification — the stretch of ACCC engagement before a notification is
 * formally filed — never appears on the public register. The pipeline infers it
 * from the order ACCC case numbers were issued in, and how firmly it can date
 * the start decides how the estimate is worded: the summary's `kind` says how
 * to read its `start_date`, and its `confidence` how much weight it carries.
 */

import { formatDateMedium } from './dates';

/** No pre-notification period is detectable — the case number was issued the day the notification landed. */
export const PRE_NOTIFICATION_NONE = 'none';
/** The start is bracketed, so it can be given as a date. */
export const PRE_NOTIFICATION_AROUND = 'around';
/** Only the earliest possible start is known, so the date is a floor rather than a point. */
export const PRE_NOTIFICATION_AFTER = 'after';
/** Only the latest possible start is known, so the date is a ceiling rather than a point. */
export const PRE_NOTIFICATION_BEFORE = 'before';

/** How much weight the estimate can carry, from the evidence behind it. */
export const PRE_NOTIFICATION_CONFIDENCE = {
  LOW: 'low',
  MEDIUM: 'medium',
  HIGH: 'high',
};

const START_WORDS = {
  [PRE_NOTIFICATION_AROUND]: 'Around',
  [PRE_NOTIFICATION_AFTER]: 'After',
  [PRE_NOTIFICATION_BEFORE]: 'Before',
};

/**
 * When pre-notification began, as the event timeline dates it ("Around 07 May
 * 2026"), or null when the summary has no date to give: no estimate, or little
 * or no pre-notification. The Android app words it the same way.
 */
export function preNotificationStart(summary) {
  const word = START_WORDS[summary?.kind];
  if (!word || !summary.start_date) return null;
  // In a narrow column it wraps after the word, not in the middle of the date.
  return `${word} ${formatDateMedium(summary.start_date).replaceAll(' ', '\u00a0')}`;
}
