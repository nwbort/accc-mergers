/**
 * The Competition Tribunal's review of a decided matter, as the stretch it
 * adds to the assessment timeline after the ACCC's determination.
 */

import { isValid } from 'date-fns';
import { APPEAL_OUTCOME, APPEAL_STATUS } from '../constants/appeal';
import { MERGER_STATUS } from '../constants/mergerStatus';
import { australianToday, formatDateMedium, parseDateOnly, toDateString } from './dates';
import { getTribunalDecision } from './mergerOutcome';

const parse = (dateStr) => {
  const date = dateStr ? parseDateOnly(dateStr) : null;
  return date && isValid(date) ? date : null;
};

/**
 * `{ filedStr, hearingStr, endStr, endLabel, concluded, closedStr, closedLabel,
 * pending, outcome, hint }`, or null when the timeline should end with the ACCC
 * as usual.
 *
 * The line ends on the last day the Tribunal has to decide, which the pipeline
 * works out from the Act (`decision_due_date` in scripts/constants/tribunal.py).
 * A review decided or withdrawn before then keeps that end, with the decision or
 * withdrawal marked where it happened (`closedStr`), as an early determination
 * sits inside the ACCC's deadline. One closed on or after that day, or with no
 * known deadline, ends on the decision or withdrawal itself (`concluded`). A live
 * one with no deadline, or past it, runs to today (`pending`).
 *
 * Left out while a public benefit application is on foot: the ACCC's clock is
 * running again alongside the review, and one line can't carry both. For the
 * same reason a review filed before the determination the axis marks (one of
 * the Phase 2 decision, on a matter since decided on public benefit grounds)
 * isn't drawn as if it followed it.
 */
export function getTribunalReview(merger) {
  const appeal = merger?.appeal;
  if (!appeal || merger.public_benefit_in_progress
    || merger.status === MERGER_STATUS.ASSESSMENT_CEASED) return null;

  const determined = parse(merger.determination_publication_date);
  const filed = parse(appeal.filed_date);
  if (!determined || !filed || filed < determined) return null;

  const filedText = `Filed ${formatDateMedium(appeal.filed_date)}${appeal.appellant ? ` by ${appeal.appellant}` : ''}`;
  const base = {
    filedStr: appeal.filed_date,
    hearingStr: appeal.hearing_date || null,
    concluded: false,
    closedStr: null,
    closedLabel: null,
    pending: false,
    outcome: null,
  };

  if (appeal.status === APPEAL_STATUS.CONCLUDED) {
    const concluded = parse(appeal.concluded_date);
    if (!concluded || concluded < filed || concluded <= determined) return null;
    const withdrawn = appeal.outcome === APPEAL_OUTCOME.WITHDRAWN;
    const when = formatDateMedium(appeal.concluded_date);
    const outcome = getTribunalDecision(merger)?.outcome ?? null;
    const closedLabel = withdrawn ? 'Appeal withdrawn' : 'Tribunal decision';
    const closedText = withdrawn
      ? `${filedText}; withdrawn ${when}.`
      : `${filedText}; decided ${when}${outcome ? `: ${outcome}` : ''}.`;
    const deadline = parse(appeal.decision_due_date);
    if (deadline && deadline > concluded) {
      return {
        ...base,
        // A hearing listed for after the review closed never took place.
        hearingStr: parse(appeal.hearing_date) < concluded ? base.hearingStr : null,
        endStr: appeal.decision_due_date,
        endLabel: 'Tribunal deadline',
        closedStr: appeal.concluded_date,
        closedLabel,
        outcome,
        hint: {
          title: 'Tribunal review',
          body: `${closedText} The Tribunal had until ${formatDateMedium(appeal.decision_due_date)} to decide.`,
        },
      };
    }
    return {
      ...base,
      endStr: appeal.concluded_date,
      endLabel: closedLabel,
      concluded: true,
      outcome,
      hint: { title: 'Tribunal review', body: closedText },
    };
  }

  // Past its deadline, the likeliest story is an extension nobody has recorded
  // yet, so the line runs to today rather than naming a day that has gone.
  const today = australianToday();
  const due = parse(appeal.decision_due_date);
  const pending = !due || due < today;
  if (pending && (today <= determined || today < filed)) return null;
  const hearingEndStr = appeal.hearing_end_date || appeal.hearing_date;
  const hearingText = hearingEndStr
    ? `; hearing ${hearingEndStr !== appeal.hearing_date ? `${formatDateMedium(appeal.hearing_date)} to ` : ''}${formatDateMedium(hearingEndStr)}`
    : '';
  const dueText = pending
    ? 'Not yet decided.'
    : `The Tribunal has until ${formatDateMedium(appeal.decision_due_date)} to decide${
      appeal.extension_days ? `, including a ${appeal.extension_days}-day extension` : ''}.`;
  return {
    ...base,
    endStr: pending ? toDateString(today) : appeal.decision_due_date,
    endLabel: pending ? 'Tribunal decision' : 'Tribunal decision due',
    pending,
    hint: { title: 'Tribunal review', body: `${filedText}${hearingText}. ${dueText}` },
  };
}
