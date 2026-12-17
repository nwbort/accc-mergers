import { EVENT_ENDPOINT } from '../config';

// Privacy-preserving feature-usage ping (see workers/mergers-digest-signup's
// POST /event). Each call just increments a per-day aggregate counter
// server-side, keyed only on the event type — no cookies or per-user
// identifiers are ever sent or stored, so usage can never be tied back to
// an individual visitor. (The track_merger event carries the merger's id,
// via trackMergerEvent(), and track_industry the ANZSIC code, via
// trackIndustryEvent(), so follows are counted per merger and per industry.)
//
// To track a new feature: add its name here and call pingFeatureEvent(...)
// at the point of use. It also has to be added to ALLOWED_EVENT_TYPES in
// workers/mergers-digest-signup/src/index.js, or the Worker rejects it.
export const FEATURE_EVENTS = {
  FEEDBACK_POPUP_DISMISSED: 'feedback_popup_dismissed',
  FEEDBACK_POPUP_CLICKED: 'feedback_popup_clicked',
  // The popup's one-tap verdict on the redesign, counted like any other event.
  DESIGN_LOVE: 'design_love',
  DESIGN_HATE: 'design_hate',
  PROMO_CARD_DISMISSED: 'promo_card_dismissed',
  PROMO_CARD_CLICKED: 'promo_card_clicked',
};

// Per-merger follow counter: `track_merger_{id}`, e.g. track_merger_MN-01016.
// The Worker accepts this family by pattern rather than by name.
export function trackMergerEvent(mergerId) {
  return `track_merger_${mergerId}`;
}

// Per-industry follow counter: `track_industry_{code}`, e.g.
// track_industry_4520 or track_industry_F. Also accepted by pattern.
export function trackIndustryEvent(code) {
  return `track_industry_${code}`;
}

// Australia Merged (/merged): the deck opened, moved past its first card,
// reached its last. Counted once per visit to the page.
export const MERGED_EVENTS = {
  OPEN: 'merged_open',
  START: 'merged_start',
  COMPLETE: 'merged_complete',
};

// One quiz pick: `merged_answer_{question}_{option}`, e.g.
// merged_answer_quiz-weekday_Friday. The option key is reduced to letters,
// digits and hyphens, as the Worker's pattern takes them. Every pick is a
// separate count, so nothing ties one reader's answers together.
export function mergedAnswerEvent(questionId, optionKey) {
  const option = String(optionKey).replace(/[^A-Za-z0-9-]+/g, '-').slice(0, 64);
  return `merged_answer_${questionId}_${option}`;
}

// A finished quiz's score: `merged_score_{n}_of_{total}`, e.g. merged_score_3_of_4.
export function mergedScoreEvent(score, total) {
  return `merged_score_${score}_of_${total}`;
}

// The closing card's share button, by how the reader shared:
// merged_share_copy, merged_share_native (the phone's share sheet),
// merged_share_linkedin, merged_share_bluesky, merged_share_email.
export function mergedShareEvent(method) {
  return `merged_share_${method}`;
}

// Fire-and-forget: must never throw or block the caller, since this is
// incidental to whatever feature the user is actually using.
export function pingFeatureEvent(type) {
  try {
    fetch(EVENT_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type }),
      keepalive: true,
    }).catch(() => {});
  } catch {
    // ignore — a feature-usage ping must never break the feature it's pinging about
  }
}
