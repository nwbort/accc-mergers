import TrackButton from './TrackButton';
import { useTracking } from '../context/TrackingContext';

/**
 * Track / stop tracking one industry, wherever an industry is shown: its own
 * page, the /industries table and the merger list's industry matches.
 *
 * `compact` drops the word on phones, leaving the bell.
 */
function IndustryTrackButton({ code, name, tone, compact = false }) {
  const { isIndustryTracked, toggleIndustryTracking } = useTracking();
  const label = (text) => (compact ? <span className="hidden sm:inline">{text}</span> : text);

  return (
    <TrackButton
      active={isIndustryTracked(code)}
      onClick={() => toggleIndustryTracking(code, name)}
      activeLabel={label('Tracking')}
      inactiveLabel={label('Track')}
      activeAriaLabel={`Stop tracking ${name}`}
      inactiveAriaLabel={`Track ${name} for new filings and determinations`}
      title="Get notified when a new merger is filed or a determination is published in this industry"
      tone={tone}
    />
  );
}

export default IndustryTrackButton;
