import { getBusinessDayProgress } from '../utils/businessDayProgress';

/**
 * "Business day X of Y" label for the merger detail header. Renders nothing
 * when the merger isn't an in-progress non-waiver assessment (see
 * getBusinessDayProgress).
 */
function BusinessDayProgress({ merger }) {
  const progress = getBusinessDayProgress(merger);
  if (!progress) return null;

  const { elapsed, total, overdue } = progress;

  return (
    <p className={`inline-flex items-center h-7 px-3 rounded-full text-xs font-semibold tabular-nums ${
      overdue ? 'bg-amber-container text-on-amber-container' : 'bg-surface-container text-gray-700'
    }`}>
      {overdue ? 'Determination overdue' : `Business day ${elapsed} of ${total}`}
    </p>
  );
}

export default BusinessDayProgress;
