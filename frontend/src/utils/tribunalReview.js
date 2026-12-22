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
 * `{ filedStr, hearingStr, endStr, endLabel, concluded, afterHearing, pending,
 * outcome, hint }`,
 * or null when the timeline should end with the ACCC as usual.
 *
 * A concluded review ends on the Tribunal's decision (or the withdrawal). A
 * live one is heading for a decision with no published date: its line runs to
 * the last hearing day, which the decision comes after (`afterHearing`), or to
 * today once that has passed or while no hearing is listed (`pending`).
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
    afterHearing: false,
    pending: false,
    outcome: null,
  };

  if (appeal.status === APPEAL_STATUS.CONCLUDED) {
    const concluded = parse(appeal.concluded_date);
    if (!concluded || concluded < filed || concluded <= determined) return null;
    const withdrawn = appeal.outcome === APPEAL_OUTCOME.WITHDRAWN;
    const when = formatDateMedium(appeal.concluded_date);
    const outcome = getTribunalDecision(merger)?.outcome ?? null;
    return {
      ...base,
      endStr: appeal.concluded_date,
      endLabel: withdrawn ? 'Appeal withdrawn' : 'Tribunal decision',
      concluded: true,
      outcome,
      hint: {
        title: 'Tribunal review',
        body: withdrawn
          ? `${filedText}; withdrawn ${when}.`
          : `${filedText}; decided ${when}${outcome ? `: ${outcome}` : ''}.`,
      },
    };
  }

  const today = australianToday();
  const hearingEndStr = appeal.hearing_end_date || appeal.hearing_date;
  const hearingEnd = parse(hearingEndStr);
  if (hearingEnd && hearingEnd > today && hearingEnd > filed) {
    const several = appeal.hearing_date && appeal.hearing_date !== hearingEndStr;
    return {
      ...base,
      endStr: hearingEndStr,
      endLabel: 'Tribunal decision due',
      afterHearing: true,
      hint: {
        title: 'Tribunal review',
        body: `${filedText}; hearing ${several ? `${formatDateMedium(appeal.hearing_date)} to ` : ''}${formatDateMedium(hearingEndStr)}, with the decision to follow.`,
      },
    };
  }
  if (today <= determined || today < filed) return null;
  return {
    ...base,
    endStr: toDateString(today),
    endLabel: 'Tribunal decision',
    pending: true,
    hint: { title: 'Tribunal review', body: `${filedText}; not yet decided.` },
  };
}
