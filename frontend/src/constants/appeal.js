/**
 * Australian Competition Tribunal appeal constants.
 *
 * An ACCC merger decision can be taken to the Australian Competition Tribunal
 * for limited merits review by one of three routes (a third party challenging
 * a clearance, a party challenging a conditional clearance, or a party
 * challenging a refusal). These `appeal_type` values and their labels mirror
 * scripts/constants/tribunal.py and must stay in sync with it and with the
 * data in data/processed/tribunal_appeals.json.
 */

export const APPEAL_TYPES = {
  PARTY_DENIAL: 'party_denial',
  PARTY_CONDITIONAL_CLEARANCE: 'party_conditional_clearance',
  THIRD_PARTY_CLEARANCE: 'third_party_clearance',
};

// Appeal lifecycle status (mirrors scripts/constants/tribunal.py). Only a
// `current` appeal makes a merger "under appeal"; a `concluded` matter keeps
// its tribunal link and documents on the detail page but drops the badge.
export const APPEAL_STATUS = {
  CURRENT: 'current',
  CONCLUDED: 'concluded',
};

// Tribunal outcome once an appeal is concluded (mirrors constants/tribunal.py).
export const APPEAL_OUTCOME = {
  AFFIRMED: 'affirmed',
  SET_ASIDE: 'set_aside',
  VARIED: 'varied',
  WITHDRAWN: 'withdrawn',
  DISMISSED: 'dismissed',
};

// outcome → full human label shown on the tribunal link card.
export const APPEAL_OUTCOME_LABELS = {
  [APPEAL_OUTCOME.AFFIRMED]: 'ACCC decision affirmed',
  [APPEAL_OUTCOME.SET_ASIDE]: 'ACCC decision set aside',
  [APPEAL_OUTCOME.VARIED]: 'ACCC decision varied',
  [APPEAL_OUTCOME.WITHDRAWN]: 'Appeal withdrawn',
  [APPEAL_OUTCOME.DISMISSED]: 'Appeal dismissed',
};

// outcome → short suffix appended to the effective determination on the status
// badge, mirroring the "· with conditions" treatment (e.g. "Approved · on
// appeal", "Not approved · confirmed on appeal").
export const APPEAL_OUTCOME_BADGE_SUFFIX = {
  [APPEAL_OUTCOME.AFFIRMED]: 'confirmed on appeal',
  [APPEAL_OUTCOME.DISMISSED]: 'confirmed on appeal',
  [APPEAL_OUTCOME.WITHDRAWN]: 'appeal withdrawn',
  [APPEAL_OUTCOME.SET_ASIDE]: 'on appeal',
  [APPEAL_OUTCOME.VARIED]: 'varied on appeal',
};

// outcome → the chip a concluded appeal leaves beside the ACCC's own
// determination (AppealBadge's `outcome`), on a card that keeps showing that
// determination rather than the one that now stands (the Phase 2 tracker).
// One word where it can be, so the chip stays on the status line; the gavel and
// the accessible name say it was on appeal.
export const APPEAL_OUTCOME_CHIP_LABELS = {
  [APPEAL_OUTCOME.AFFIRMED]: 'Upheld',
  [APPEAL_OUTCOME.SET_ASIDE]: 'Overturned',
  [APPEAL_OUTCOME.VARIED]: 'Varied',
  [APPEAL_OUTCOME.WITHDRAWN]: 'Appeal withdrawn',
  [APPEAL_OUTCOME.DISMISSED]: 'Appeal dismissed',
};

// appeal_type → short human label shown on the tribunal link card.
export const APPEAL_TYPE_LABELS = {
  [APPEAL_TYPES.PARTY_DENIAL]: 'Appeal against refusal',
  [APPEAL_TYPES.PARTY_CONDITIONAL_CLEARANCE]: 'Appeal against conditional clearance',
  [APPEAL_TYPES.THIRD_PARTY_CLEARANCE]: 'Third party appeal against clearance',
};

// Fallback used when an appeal_type is missing or unrecognised.
export const DEFAULT_APPEAL_LABEL = 'Under review at the Competition Tribunal';

/**
 * The determination that now stands for a matter, plus the short suffix that
 * explains why it changed.
 *
 * Once a tribunal appeal has concluded, the effective determination — the
 * outcome the Tribunal left in place — takes over from the ACCC's original
 * one, with a suffix noting whether it was confirmed or overturned. A current
 * appeal is flagged separately (AppealBadge) and leaves the ACCC determination
 * untouched.
 *
 * `conditions` is whether the standing determination carries conditions when
 * the Tribunal decided that itself (`effective_has_conditions`: a refusal set
 * aside for a conditional clearance, conditions varied away), and null when
 * it didn't, leaving the matter's own `has_conditions` to speak.
 *
 * Shared by StatusBadge and MergerOutcomeBanner so the badge and the banner
 * can never disagree about what a matter's outcome is.
 */
export function resolveEffectiveDetermination(determination, appeal) {
  const concluded =
    appeal && appeal.status === APPEAL_STATUS.CONCLUDED ? appeal : null;
  const conditions = concluded?.effective_has_conditions;
  return {
    determination: concluded?.effective_determination || determination,
    appealSuffix: concluded
      ? APPEAL_OUTCOME_BADGE_SUFFIX[concluded.outcome] || null
      : null,
    conditions: typeof conditions === 'boolean' ? conditions : null,
  };
}
