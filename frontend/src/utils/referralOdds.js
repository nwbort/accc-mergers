/**
 * A live Phase 1 matter's estimated chance of a Phase 2 referral, from
 * referral-probability-by-day.json (scripts/generate/static_data/referral_model.py).
 *
 * The file's `probabilities` are the curve for a reference matter (a short
 * questionnaire, no timeline extension), indexed by elapsed business day.
 * Its `adjustments` are log-odds added for what is known about this matter:
 *
 * - `many_questions` when its at-filing questionnaire
 *   (`phase_1_estimate.question_count`) asked at least `many_questions_min`
 *   questions, or `questions_unknown` while the count isn't known yet;
 * - `extension` once its timeline has been extended other than for a remedy
 *   offer.
 *
 * The Python module's `predict` is the same formula; its tests restate this
 * one, so change both together.
 */
import { isExtensionTitle } from './timelineExtensions';

const MAX_PROBABILITY = 0.99;
const MIN_PROBABILITY = 0.001;

const clamp = (p) => Math.min(Math.max(p, MIN_PROBABILITY), 1 - MIN_PROBABILITY);

/** Whether a Phase 1 extension the model counts has been granted. */
export function hasCountedExtension(merger) {
  return (merger?.events || []).some(
    (e) => isExtensionTitle(e?.title) && !/remedy/i.test(e.title)
  );
}

/**
 * `{ probability, manyQuestions, extension }` for `merger` at business day
 * `elapsed`, or null when the model file has no curve. The two flags say
 * which adjustments moved the estimate (always false for a file without
 * adjustments, which is read as the bare curve).
 */
export function referralOdds(model, merger, elapsed) {
  const probabilities = model?.probabilities;
  if (!Array.isArray(probabilities) || probabilities.length === 0) return null;
  const base = probabilities[Math.min(Math.max(elapsed, 0), probabilities.length - 1)];
  if (typeof base !== 'number') return null;

  const adjustments = model.adjustments;
  if (!adjustments) return { probability: base, manyQuestions: false, extension: false };

  const count = merger?.phase_1_estimate?.question_count;
  const known = Number.isFinite(count);
  const manyQuestions = known && count >= (model.many_questions_min ?? Infinity);
  const extension = hasCountedExtension(merger);

  const p = clamp(base);
  let z = Math.log(p / (1 - p));
  if (!known) z += adjustments.questions_unknown ?? 0;
  else if (manyQuestions) z += adjustments.many_questions ?? 0;
  if (extension) z += adjustments.extension ?? 0;

  return {
    probability: Math.min(1 / (1 + Math.exp(-z)), MAX_PROBABILITY),
    manyQuestions,
    extension,
  };
}
