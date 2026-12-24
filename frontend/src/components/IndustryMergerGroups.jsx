import { Link } from 'react-router';
import { mergerPath } from '../utils/slug';
import { groupMergersByPhase } from '../utils/industryGroups';
import { formatDateMedium } from '../utils/dates';
import MergerCardFace from './MergerCardFace';
import { getOutcomeCardTint } from '../constants/outcomeCard';
import { MERGER_CARD_MOTION } from '../utils/classNames';

// Per-phase accent styling. Literal class strings so Tailwind picks them up.
const GROUP_STYLES = {
  'Phase 2': { bar: 'bg-phase-2', pill: 'bg-phase-2-pale text-phase-2-dark' },
  'Phase 1': { bar: 'bg-phase-1', pill: 'bg-phase-1-pale text-phase-1-dark' },
  'Waiver': { bar: 'bg-waiver', pill: 'bg-waiver-pale text-waiver-dark' },
};

/**
 * Render an industry's mergers split into Phase 2 / Phase 1 / Waiver groups,
 * each under a colour-accented section header with a count. Empty groups are
 * skipped. The cards are the merger list's. Each group's header is pinned
 * while its cards scroll: under the navbar, moving with it as it slides away
 * and back (`--top-bar`, set by Navbar with the same 300ms transition).
 *
 * `compact` is for the industries list, whose expanded rows scroll in a box of
 * their own: the same cards drawn smaller without the id and dates, and the
 * headers pinned to the top of that box.
 */
function IndustryMergerGroups({ mergers, compact = false }) {
  const groups = groupMergersByPhase(mergers);

  return (
    <div className={compact ? 'space-y-5' : 'space-y-7'}>
      {groups.map((group) => {
        const style = GROUP_STYLES[group.key] || GROUP_STYLES['Phase 1'];
        return (
          <section key={group.key}>
            <div className={`flex items-center gap-2.5 -mx-1 mb-2 px-1 sticky z-10 bg-surface-container-low ${
              compact ? 'top-0 py-1' : 'top-[var(--top-bar,4rem)] py-2 transition-[top] duration-300'
            }`}>
              <span className={`h-4 w-1 rounded-full ${style.bar}`} aria-hidden="true" />
              <h3 className="text-sm font-semibold text-gray-900">{group.label}</h3>
              <span className={`inline-flex items-center justify-center min-w-[1.375rem] px-1.5 h-5 rounded-full text-[11px] font-semibold ${style.pill}`}>
                {group.mergers.length}
              </span>
            </div>
            <div className={`grid grid-cols-1 lg:grid-cols-2 ${compact ? 'gap-2' : 'gap-3'}`}>
              {group.mergers.map((merger) => {
                // The merger list's card (MergerCardFace), tinted the same
                // way, without the Track button.
                const statusInput = {
                  status: merger.status,
                  determination: merger.determination,
                  hasConditions: merger.has_conditions,
                };
                return (
                  <Link
                    key={merger.merger_id}
                    to={mergerPath(merger.merger_id, merger.merger_name)}
                    className={`group block rounded-2xl px-4 ${compact ? 'scroll-mt-10 py-2.5' : 'scroll-mt-28 py-3.5'} ${getOutcomeCardTint(statusInput)} ${MERGER_CARD_MOTION}`}
                    aria-label={`View merger details for ${merger.merger_name}`}
                  >
                    <MergerCardFace
                      {...statusInput}
                      flags={{
                        waiver: merger.is_waiver,
                        underAppeal: merger.under_appeal,
                        underJudicialReview: merger.under_judicial_review,
                      }}
                      name={merger.merger_name}
                      Heading="h4"
                      compact={compact}
                      meta={compact ? [] : [
                        merger.merger_id,
                        merger.notification_date && `${merger.is_waiver ? 'Applied' : 'Notified'} ${formatDateMedium(merger.notification_date)}`,
                        merger.determination_date && `Determined ${formatDateMedium(merger.determination_date)}`,
                      ]}
                    />
                  </Link>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}

export default IndustryMergerGroups;
