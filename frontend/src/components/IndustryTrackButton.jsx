import BellIcon from './BellIcon';
import TrackButton from './TrackButton';
import { useTracking } from '../context/TrackingContext';

const TITLE = 'Get notified when a new merger is filed or a determination is published in this industry';

/**
 * Track / stop tracking one industry, wherever an industry is shown: its own
 * page, the /industries table and the merger list's industry matches.
 *
 * `compact` drops the word on phones, leaving the bell. `iconOnly` is the
 * bare bell a merger card carries (MergerListCard), on a white disc while
 * tracked, for the industry tiles above those cards.
 */
function IndustryTrackButton({ code, name, compact = false, iconOnly = false }) {
  const { isIndustryTracked, toggleIndustryTracking } = useTracking();
  const tracked = isIndustryTracked(code);
  const toggle = () => toggleIndustryTracking(code, name);
  const trackLabel = `Track ${name} for new filings and determinations`;
  const untrackLabel = `Stop tracking ${name}`;

  if (iconOnly) {
    return (
      <button
        type="button"
        onClick={toggle}
        aria-pressed={tracked}
        aria-label={tracked ? untrackLabel : trackLabel}
        title={tracked ? 'Tracking' : 'Track'}
        className={`press-morph -mr-1.5 inline-flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full ${
          tracked
            ? 'bg-white text-primary'
            : 'text-gray-600 hover:bg-gray-900/[0.08] hover:text-gray-900'
        }`}
      >
        <BellIcon filled={tracked} className="h-4 w-4" />
      </button>
    );
  }

  const label = (text) => (compact ? <span className="hidden sm:inline">{text}</span> : text);
  return (
    <TrackButton
      active={tracked}
      onClick={toggle}
      activeLabel={label('Tracking')}
      inactiveLabel={label('Track')}
      activeAriaLabel={untrackLabel}
      inactiveAriaLabel={trackLabel}
      title={TITLE}
    />
  );
}

export default IndustryTrackButton;
