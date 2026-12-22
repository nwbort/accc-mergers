import { calculateDuration } from '../utils/dates';
import CardCollapseGrid from './CardCollapseGrid';
import MergerGridCard from './MergerGridCard';

// Completed Phase 2 matters, drawn as the merger list draws a matter
// (MergerGridCard): the outcome's shape and words, with conditions folded in,
// the Refiled, Under appeal and Under judicial review badges on the status
// line, then the id and how long the review took. The outcome is always the
// ACCC's own Phase 2 determination, as the summary above counts it, so a
// concluded appeal is a badge too ("Overturned on appeal") rather than
// replacing it. A public benefit
// application made after the determination joins that line, saying the
// matter isn't over or what the public benefit determination was. Nine show
// before the toggle (three full rows on the three-column grid).
const VISIBLE_DESKTOP = 9;

function publicBenefitNote(item) {
  if (item.public_benefit_in_progress) return 'Public benefit phase';
  if (item.public_benefits_determination) return `Public benefit: ${item.public_benefits_determination}`;
  return null;
}

function Phase2CompletedCards({ matters }) {
  return (
    <CardCollapseGrid
      items={matters}
      visibleDesktop={VISIBLE_DESKTOP}
      getKey={(item) => item.merger_id}
      renderBody={(item) => {
        const duration = calculateDuration(item.referral_date, item.determination_date);
        const publicBenefit = publicBenefitNote(item);
        return (
          <MergerGridCard
            mergerId={item.merger_id}
            mergerName={item.merger_name}
            statusInput={{ determination: item.determination, hasConditions: item.has_conditions }}
            flags={{
              refiled: item.is_refiled,
              underAppeal: item.under_appeal,
              appealOutcome: item.appeal_outcome,
              underJudicialReview: item.under_judicial_review,
            }}
            meta={[
              <span key="id">{item.merger_id}</span>,
              duration !== null && (
                <span key="duration" className="tabular-nums">{duration} days in Phase 2</span>
              ),
              publicBenefit && <span key="pb">{publicBenefit}</span>,
            ]}
          />
        );
      }}
    />
  );
}

export default Phase2CompletedCards;
