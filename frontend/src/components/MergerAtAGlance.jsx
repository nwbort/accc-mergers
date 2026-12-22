import ExternalLinkIcon from './ExternalLinkIcon';
import { CARD, CARD_TITLE, SECTION_HEADING } from '../utils/classNames';
import { formatDateMedium, isDatePast } from '../utils/dates';
import { MERGER_STATUS } from '../constants/mergerStatus';
import { APPEAL_STATUS, APPEAL_OUTCOME_LABELS } from '../constants/appeal';
import { judicialReviewState } from '../constants/judicialReview';
import {
  getDeterminationDocUrl,
  getMergerTribunalDecisionDocUrl,
  getPhase2DeterminationDocUrl,
  getTribunalDecision,
} from '../utils/mergerOutcome';

const sameDay = (a, b) => (a || '').slice(0, 10) === (b || '').slice(0, 10);

/**
 * The record of a matter in rows, after the Android app's Facts card: when it
 * was filed, each phase's outcome and date, the Tribunal's decision, how long
 * a phase 1 like it usually takes while it is still in one. What is still to come is
 * MergerComingUp's; this is what has happened, plus an overdue deadline,
 * which is no longer "coming up" but is still the fact that matters.
 */
function factRows(merger) {
  const rows = [];
  const add = (label, value, on, url) => { if (value) rows.push({ label, value, on, url }); };
  const date = (value) => (value ? formatDateMedium(value) : null);
  // An outcome linked to the document it was given in, its date beneath it.
  const addOutcome = (label, outcome, value, url) => add(label, outcome, date(value), url);

  add(merger.is_waiver ? 'Applied' : 'Notified', date(merger.effective_notification_datetime));
  if (merger.original_notification_datetime
      && !sameDay(merger.original_notification_datetime, merger.effective_notification_datetime)) {
    add('First notified', date(merger.original_notification_datetime));
  }
  if (merger.phase_1_determination === MERGER_STATUS.REFERRED_TO_PHASE_2) {
    add('Referred to phase 2', date(merger.phase_1_determination_date));
  }
  if (merger.phase_2_determination) {
    addOutcome('Phase 2 determination', merger.phase_2_determination,
      merger.phase_2_determination_date, getPhase2DeterminationDocUrl(merger));
  }
  add('Public benefit application', date(merger.public_benefit_application_date));
  const tribunalDecision = getTribunalDecision(merger);
  if (tribunalDecision) {
    // Two bodies have now decided, so a bare "Determined" would read as the
    // date of the outcome in the header. Name each, and leave out the ACCC's
    // when it is the phase 2 determination above.
    if (merger.accc_determination && !(merger.phase_2_determination
      && sameDay(merger.phase_2_determination_date, merger.determination_publication_date))) {
      addOutcome('ACCC determination', merger.accc_determination,
        merger.determination_publication_date, getDeterminationDocUrl(merger));
    }
    addOutcome('Tribunal determination', tribunalDecision.outcome,
      tribunalDecision.date, getMergerTribunalDecisionDocUrl(merger));
  } else if (merger.determination_publication_date) {
    add('Determined', date(merger.determination_publication_date));
  } else if (
    merger.end_of_determination_period
    && isDatePast(merger.end_of_determination_period)
    && merger.status === MERGER_STATUS.UNDER_ASSESSMENT
  ) {
    add('Determination was due', date(merger.end_of_determination_period));
  }
  add('Ceased', date(merger.ceased_date));

  // While a notification is still in phase 1, how long ones like it take
  // (static_data/phase1_estimate.py): the at-filing forecast.
  const estimate = merger.phase_1_estimate;
  if (estimate?.expected_business_days && !merger.is_waiver
      && !merger.determination_publication_date && !merger.phase_1_determination
      && merger.status === MERGER_STATUS.UNDER_ASSESSMENT) {
    // A forecast, so it reads as one: "about 20", not a figure with its
    // spread in brackets.
    add('Typical phase 1', `About ${estimate.expected_business_days} business days`);
  }
  return rows;
}

const LINK = 'inline-flex items-center gap-1 text-primary hover:text-primary-dark transition-colors';

function MergerAtAGlance({ merger, showDeterminationField, determinationDocUrl, tribunalMatters, judicialReviews }) {
  const rows = factRows(merger);
  const severalMatters = tribunalMatters.length > 1;
  const severalReviews = judicialReviews.length > 1;

  return (
    <section className={`${CARD} p-6`} aria-labelledby="at-a-glance-heading">
      <h2 id="at-a-glance-heading" className={`${CARD_TITLE} mb-2`}>At a glance</h2>
      <dl className="divide-y divide-surface-container-high">
        {rows.map(({ label, value, on, url }) => (
          <div key={label} className="flex items-baseline justify-between gap-4 py-2.5">
            <dt className="text-sm text-gray-600">{label}</dt>
            <dd className="text-sm font-semibold text-gray-900 text-right tabular-nums">
              {url ? (
                <a
                  href={url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={LINK}
                  aria-label={`${label}: ${value} (document, opens in new tab)`}
                >
                  {value}
                  <ExternalLinkIcon />
                </a>
              ) : value}
              {on && <>{' '}<span className="block text-xs font-normal text-gray-600">{on}</span></>}
            </dd>
          </div>
        ))}
      </dl>

      {/* Kept for the rare matter carrying a determination getDecidedOutcome
          doesn't recognise as an ending; otherwise the header says it. */}
      {showDeterminationField && (
        <div className="mt-4 pt-4 border-t border-surface-container-high">
          <h3 className={`${SECTION_HEADING} mb-1.5`}>Determination</h3>
          <p className="text-sm font-semibold text-gray-900">
            {determinationDocUrl ? (
              <a
                href={determinationDocUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={LINK}
                aria-label={`View determination document: ${merger.accc_determination} (opens in new tab)`}
              >
                {merger.accc_determination}
                <ExternalLinkIcon />
              </a>
            ) : (
              merger.accc_determination
            )}
          </p>
        </div>
      )}

      {tribunalMatters.length > 0 && (
        <div className="mt-4 pt-4 border-t border-surface-container-high">
          <h3 className={`${SECTION_HEADING} mb-1.5`}>
            {severalMatters ? 'Tribunal appeals' : 'Tribunal appeal'}
          </h3>
          <ul className="space-y-1">
            {tribunalMatters.map((appeal, i) => {
              const state = appeal.status === APPEAL_STATUS.CONCLUDED
                ? (APPEAL_OUTCOME_LABELS[appeal.outcome] || 'Concluded')
                : 'Ongoing';
              // With several matters, each says which it is.
              const text = severalMatters && appeal.tribunal_number
                ? `${appeal.tribunal_number}: ${state}`
                : state;
              return (
                <li key={appeal.tribunal_number || i} className="text-sm font-semibold text-gray-900">
                  {appeal.tribunal_url ? (
                    <a
                      href={appeal.tribunal_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={LINK}
                      aria-label={`View this matter on the Australian Competition Tribunal website${appeal.tribunal_number ? ` (${appeal.tribunal_number})` : ''}: ${state}`}
                    >
                      {text}
                      <ExternalLinkIcon />
                    </a>
                  ) : (
                    text
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {judicialReviews.length > 0 && (
        <div className="mt-4 pt-4 border-t border-surface-container-high">
          <h3 className={`${SECTION_HEADING} mb-1.5`}>
            {severalReviews ? 'Judicial reviews' : 'Judicial review'}
          </h3>
          <ul className="space-y-1">
            {judicialReviews.map((review, i) => {
              const state = judicialReviewState(review);
              const text = severalReviews && review.case_number
                ? `${review.case_number}: ${state}`
                : state;
              return (
                <li key={review.case_number || i} className="text-sm font-semibold text-gray-900">
                  {review.case_url ? (
                    <a
                      href={review.case_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={LINK}
                      aria-label={`View this file on the Commonwealth Courts Portal${review.case_number ? ` (${review.case_number})` : ''}: ${state}`}
                    >
                      {text}
                      <ExternalLinkIcon />
                    </a>
                  ) : (
                    text
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}

export default MergerAtAGlance;
