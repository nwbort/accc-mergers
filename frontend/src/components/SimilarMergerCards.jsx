import MergerCardFace from './MergerCardFace';
import MergerSwapLink from './MergerSwapLink';
import { getOutcomeCardTint } from '../constants/outcomeCard';
import { MERGER_CARD_MOTION } from '../utils/classNames';

/**
 * Mergers like this one, as the merger list draws them (MergerCardFace on the
 * outcome's tint), so a matter looks the same here as it does on /mergers.
 * The parties stand in for the list card's dates, which a similar-merger
 * summary doesn't carry and which matter less here than who was involved.
 */
function SimilarMergerCards({ mergers }) {
  return (
    <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {mergers.map((similar) => {
        const statusInput = { status: similar.status, determination: similar.accc_determination };
        const parties = [
          (similar.acquirers || []).join(', '),
          (similar.targets || []).join(', '),
        ].filter(Boolean).join(' → ');
        return (
          <li key={similar.merger_id}>
            <MergerSwapLink
              mergerId={similar.merger_id}
              mergerName={similar.merger_name}
              className={`group block h-full rounded-2xl px-4 py-3.5 ${getOutcomeCardTint(statusInput)} ${MERGER_CARD_MOTION} focus:outline-none focus-visible:ring-2 focus-visible:ring-primary`}
            >
              <MergerCardFace
                {...statusInput}
                Heading="h3"
                name={similar.merger_name}
                meta={[similar.merger_id]}
              />
              {parties && <p className="mt-1 line-clamp-2 text-xs text-gray-600">{parties}</p>}
            </MergerSwapLink>
          </li>
        );
      })}
    </ul>
  );
}

export default SimilarMergerCards;
