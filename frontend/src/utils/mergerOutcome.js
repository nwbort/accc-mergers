/**
 * How a merger's result — or, until it has one, its standing — is read out of
 * its record.
 *
 * The merger detail page fills its header card with the colour of whatever the
 * matter is carrying, and MergerOutcomeHeading states that on top of it, so
 * both need the same answer to "what is this matter carrying, and has it
 * finished?". That answer lives here rather than in either of them so the page
 * and the heading cannot disagree.
 */

import { MERGER_STATUS, PHASES, isPublicBenefitStage } from '../constants/mergerStatus';
import {
  APPEAL_OUTCOME,
  APPEAL_OUTCOME_LABELS,
  APPEAL_STATUS,
  resolveEffectiveDetermination,
} from '../constants/appeal';
import { UNDER_JUDICIAL_REVIEW_LABEL } from '../constants/judicialReview';

// Determinations that end a matter. A live matter's accc_determination is null,
// so a decided outcome only ever appears once the register has published one.
const DECIDED_DETERMINATIONS = new Set([
  MERGER_STATUS.APPROVED,
  MERGER_STATUS.NOT_APPROVED,
  MERGER_STATUS.NOT_OPPOSED,
  MERGER_STATUS.DECLINED,
]);

/**
 * The outcome that now stands for a matter, or null while it is still running.
 *
 * `outcome` is the effective determination — a concluded tribunal appeal can
 * replace the ACCC's own — and `appealSuffix` says why it changed, exactly as
 * StatusBadge shows it.
 */
export function getDecidedOutcome(merger) {
  if (!merger) return null;
  const ceased = merger.status === MERGER_STATUS.ASSESSMENT_CEASED;
  if (merger.status !== MERGER_STATUS.ASSESSMENT_COMPLETED && !ceased) return null;

  const { determination, appealSuffix } = resolveEffectiveDetermination(
    merger.accc_determination,
    merger.appeal
  );
  if (determination && DECIDED_DETERMINATIONS.has(determination)) {
    return { outcome: determination, appealSuffix, ceased: false };
  }
  // A ceased assessment never gets a determination — the ACCC simply stops.
  if (ceased) {
    return { outcome: MERGER_STATUS.ASSESSMENT_CEASED, appealSuffix, ceased: true };
  }
  return null;
}

/**
 * What the detail page's header block is speaking for, decided or not.
 *
 * Every matter has one: the outcome once it has finished, otherwise whatever
 * it is carrying while it runs — a determination that doesn't end the matter
 * (a phase 2 referral) if there is one, else the register's status. That
 * precedence mirrors StatusBadge, which the header took over from: the page
 * must never say less than the badge in the corner used to.
 *
 * `decided` keeps the two apart, since "the ACCC determined X" and "this
 * matter is sitting at X" are different claims and are introduced differently
 * to a screen reader.
 */
export function getHeaderStatus(merger) {
  const decided = getDecidedOutcome(merger);
  if (decided) {
    return { label: decided.outcome, appealSuffix: decided.appealSuffix, decided: true };
  }
  // No appealSuffix while a matter is live: a suffix says how the Tribunal
  // changed the determination that stands, and there isn't one to change yet.
  const { determination } = resolveEffectiveDetermination(
    merger?.accc_determination,
    merger?.appeal
  );
  const label = determination || merger?.status;
  return label ? { label, appealSuffix: null, decided: false } : null;
}

/**
 * How the public benefit phase qualifies a decided matter's outcome, or null.
 *
 * Once decided, the outcome is one reached on public benefit grounds, not the
 * competition test. While the application runs the status line says only
 * "Under assessment", like any live matter, with the phase set beside it.
 */
export function getPublicBenefitQualifier(merger) {
  if (merger?.public_benefits_determination) return 'after public benefit review';
  return null;
}

/**
 * The phase a matter is in (or was decided in), short enough to sit beside the
 * status on the header line: "Phase 1", not "Phase 1 - initial assessment".
 *
 * Null where the line already says it — a waiver wears its own chip, "Referred
 * to phase 2" names the phase, and "after public benefit review" names the
 * public benefit phase. The register's "Public benefit phase" is shortened to
 * "Public benefits".
 */
export function getStageLabel(merger) {
  const stage = merger?.stage;
  if (!stage || merger.is_waiver || stage.startsWith(PHASES.WAIVER)) return null;
  if (getPublicBenefitQualifier(merger)) return null;
  const short = isPublicBenefitStage(stage) ? 'Public benefits' : stage.split(' - ')[0].trim();
  const headerLabel = getHeaderStatus(merger)?.label ?? '';
  if (headerLabel.toLowerCase().includes(short.toLowerCase())) return null;
  return short;
}

/**
 * Whether `outcome`, the one now standing, is a clearance with conditions. A
 * concluded Tribunal review that settled the conditions itself speaks for
 * them; otherwise the ACCC's own flag does, on its own clearance.
 */
function isConditionalOutcome(merger, outcome) {
  if (outcome !== MERGER_STATUS.APPROVED) return false;
  const { conditions } = resolveEffectiveDetermination(
    merger.accc_determination,
    merger.appeal
  );
  return conditions ?? (
    Boolean(merger.has_conditions) && merger.accc_determination === MERGER_STATUS.APPROVED
  );
}

/**
 * The Tribunal's decision on a matter, `{ outcome, date }`, or null while a
 * review is live, for one withdrawn (which decides nothing) and without one.
 *
 * Read from the appeal record rather than the event timeline, since a decision
 * is recorded the day it is handed down and its documents can follow later.
 * `outcome` is the determination it left standing, or what it did to the
 * ACCC's when the record doesn't say what stands.
 */
export function getTribunalDecision(merger) {
  const appeal = merger?.appeal;
  if (appeal?.status !== APPEAL_STATUS.CONCLUDED
    || !appeal.outcome
    || appeal.outcome === APPEAL_OUTCOME.WITHDRAWN) return null;
  const stands = appeal.effective_determination;
  const outcome = stands
    ? `${stands}${isConditionalOutcome(merger, stands) ? ' with conditions' : ''}`
    : APPEAL_OUTCOME_LABELS[appeal.outcome];
  return outcome ? { outcome, date: appeal.concluded_date ?? null } : null;
}

/**
 * The status line's outcome as text: the header label plus whatever qualifies
 * it, e.g. "Approved with conditions" or "Not approved · confirmed on appeal".
 *
 * Qualifiers are part of what the outcome *is*, so they are set in its own run
 * of text rather than boxed off beside it. "Approved with conditions" is the
 * outcome's own name (see MERGER_STATUS.APPROVED_WITH_CONDITIONS); a concluded
 * appeal's result takes a dot, since "Not approved confirmed on appeal" would
 * read as one phrase. An outcome reached in the public benefit phase says so,
 * the same way. The conditions flag mirrors StatusBadge: a stale flag on any
 * other outcome stays hidden rather than reading as a conditional clearance.
 */
export function getOutcomeText(merger) {
  const headerStatus = getHeaderStatus(merger);
  if (!headerStatus) return null;
  const { label, appealSuffix } = headerStatus;
  const conditional = isConditionalOutcome(merger, label);
  const publicBenefit = getPublicBenefitQualifier(merger);
  return `${label}${conditional ? ' with conditions' : ''}${publicBenefit ? ` · ${publicBenefit}` : ''}${appealSuffix ? ` · ${appealSuffix}` : ''}`;
}

/**
 * Phase and status as one phrase, for text that leaves the page (share posts,
 * email subjects): "Phase 1 approved", "Phase 2 under assessment", "Waiver
 * not approved". A live appeal or judicial review follows as a second status,
 * as it does on the header line: "Phase 2 not approved · Under appeal".
 *
 * The phase is left off where the status already names it ("Referred to
 * phase 2") or the outcome carries the public benefit qualifier, as on the
 * header line (getStageLabel).
 */
export function getPhaseStatus(merger) {
  const outcome = getOutcomeText(merger);
  if (!outcome) return null;
  const phase = merger.is_waiver ? 'Waiver' : getStageLabel(merger);
  const status = phase ? `${phase} ${outcome.charAt(0).toLowerCase()}${outcome.slice(1)}` : outcome;
  return [
    status,
    merger.under_appeal && 'Under appeal',
    merger.under_judicial_review && UNDER_JUDICIAL_REVIEW_LABEL,
  ].filter(Boolean).join(' · ');
}

/**
 * The determination a determination event records. A matter that went on to
 * the public benefit phase has two — the Phase 2 determination and the public
 * benefit one — so the event is matched to its phase: by the phase the event is
 * filed under, then by date, falling back to the headline determination. The
 * phase comes first because the dates needn't agree: MN-65005's Phase 2
 * determination document is dated 22 September, but the register (and so
 * phase_2_determination_date) has the determination as 23 September.
 */
export function determinationForEvent(merger, event) {
  if (event?.phase === 'Public benefit' && merger?.public_benefits_determination) {
    return merger.public_benefits_determination;
  }
  if (event?.phase === 'Phase 2' && merger?.phase_2_determination) {
    return merger.phase_2_determination;
  }
  const day = event?.date?.slice(0, 10);
  if (day) {
    if (merger?.public_benefits_determination
      && merger.public_benefits_determination_date?.slice(0, 10) === day) {
      return merger.public_benefits_determination;
    }
    if (merger?.phase_2_determination
      && merger.phase_2_determination_date?.slice(0, 10) === day) {
      return merger.phase_2_determination;
    }
  }
  return merger?.accc_determination ?? null;
}

// Latest-dated of the events matching `predicate` — a matter that went on to
// the public benefit phase carries its Phase 2 documents as well as the public
// benefit ones, and it is the latest that the headline determination is about.
function latestEvent(events, predicate) {
  return events
    .filter(predicate)
    .reduce((latest, e) => (!latest || (e.date || '') > (latest.date || '') ? e : latest), null);
}

/**
 * The document that carries the ACCC's reasons: a Phase 2 matter publishes a
 * separate statement of reasons, everything else puts them in the
 * determination itself. The Tribunal's documents share the timeline and can
 * be titled the same way, so they are left out.
 */
export function getDeterminationDocUrl(merger) {
  const events = (merger?.events || []).filter((e) => !e.is_appeal);
  if (merger?.phase_2_determination) {
    const statement = latestEvent(
      events,
      (e) => e.url_gh && e.title?.toLowerCase().includes('statement of reasons')
    );
    if (statement) return statement.url_gh;
  }
  return latestEvent(events, (e) => e.is_determination_event)?.url_gh ?? null;
}

/**
 * The same for the Phase 2 determination in particular, which on a matter
 * that went on to the public benefit phase is not the latest one.
 */
export function getPhase2DeterminationDocUrl(merger) {
  if (!merger?.phase_2_determination) return null;
  const applied = merger.public_benefit_application_date;
  return getDeterminationDocUrl({
    ...merger,
    events: (merger.events || []).filter((e) => e.phase !== 'Public benefit'
      && !(applied && (e.date || '') > applied)),
  });
}

// How well a Tribunal document answers "what did it decide, and why?": its
// full reasons, then the summary it hands down while those are being cleared
// for publication, then the bare determination, which is only the orders
// (MN-01068's is two pages). 0 is not a decision at all.
function decisionDocumentRank(description = '') {
  if (!/\b(determination|decision|reasons|judgment)\b/i.test(description)) return 0;
  if (/\bsummary\b/i.test(description)) return 2;
  return /\breasons\b/i.test(description) ? 3 : 1;
}

// The Tribunal's own documents have no filer, or a placeholder dash.
const isTribunalIssued = (doc) => /^[\s\-–—]*$|tribunal/i.test(doc.filed_by ?? '');

/**
 * The Tribunal's decision on one of its matters (an entry of `appeals`), or
 * null while there isn't one. Links the summary until the full reasons are
 * published, then those.
 *
 * Only documents from the day the matter concluded count: the Tribunal titles
 * its rulings along the way "Determination" too (MN-01068 has two).
 */
export function getTribunalDecisionDocUrl(appeal) {
  if (appeal?.status !== APPEAL_STATUS.CONCLUDED
    || !appeal.concluded_date
    || appeal.outcome === APPEAL_OUTCOME.WITHDRAWN) return null;
  const concluded = appeal.concluded_date.slice(0, 10);
  const best = (appeal.documents || [])
    .map((doc) => ({
      url: doc.url_gh || doc.url,
      date: (doc.date || '').slice(0, 10),
      rank: isTribunalIssued(doc) ? decisionDocumentRank(doc.description) : 0,
    }))
    .filter((doc) => doc.url && doc.rank && doc.date >= concluded)
    // Between equals the earliest, so a later ruling on costs doesn't take over.
    .sort((a, b) => b.rank - a.rank || a.date.localeCompare(b.date))[0];
  return best?.url ?? null;
}

/**
 * The document behind getTribunalDecision: with several matters, one that
 * reached the outcome the merger-level `appeal` summary reports.
 */
export function getMergerTribunalDecisionDocUrl(merger) {
  if (!getTribunalDecision(merger)) return null;
  for (const appeal of merger.appeals || []) {
    const url = appeal.outcome === merger.appeal.outcome && getTribunalDecisionDocUrl(appeal);
    if (url) return url;
  }
  return null;
}
