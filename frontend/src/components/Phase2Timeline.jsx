import { Link } from 'react-router';
import { mergerPath } from '../utils/slug';
import { australianToday, formatDateMedium, toDateString } from '../utils/dates';
import { CARD } from '../utils/classNames';
import { ABOVE_LINE, BELOW_LINE, clampedLabelStyle, percentAlong } from '../utils/timelineAxis';

// The NOCC label sits in a fixed-width box centred on its dot — the same
// technique MergerTimeline uses for its mid-axis label: the box's centre is
// clamped to stay NOCC_HALF in from each track end, so it tracks the dot
// through the middle of the track and, near an edge, stops there while the
// dot keeps going — never overlapping the referred / determination-due end
// labels, and (unlike a width-relative translate) behaves the same on a
// narrow mobile track.
const NOCC_BOX = '9.5rem';
const NOCC_HALF = '4.75rem';
const NOCC_EDGE_ALIGN = 10; // within this % of an end, align text to that end

// The bar is M3 Expressive's linear progress indicator, as on the detail
// page's assessment timeline: the elapsed stretch is the active indicator, a
// gap, then the remaining track ending in its stop indicator, with today as
// the slider's handle in the gap. Half the handle's width plus the gap either
// side of it:
const TODAY_CUT_PX = 2 + 4;

function MatterBar({ matter }) {
  const { merger_id, merger_name, referral_date, nocc_date, nocc_issued, end_of_determination_period } = matter;

  const todayPercent = percentAlong(toDateString(australianToday()), referral_date, end_of_determination_period);
  const noccPercent = percentAlong(nocc_date, referral_date, end_of_determination_period);

  const noccLabelStyle = noccPercent === null ? null : {
    width: NOCC_BOX,
    maxWidth: '100%',
    ...clampedLabelStyle(noccPercent, NOCC_HALF, 'translateX(-50%)'),
    textAlign: noccPercent < NOCC_EDGE_ALIGN ? 'left' : noccPercent > 100 - NOCC_EDGE_ALIGN ? 'right' : 'center',
  };

  return (
    <li className="group relative -mx-3 rounded-xl px-3 py-4 transition-colors hover:bg-gray-900/[0.04]">
      <Link
        to={mergerPath(merger_id, merger_name)}
        className="block text-sm font-semibold text-gray-900 transition-colors truncate mb-3 group-hover:text-primary after:absolute after:inset-0"
      >
        {merger_name}
      </Link>

      <div className="flex items-stretch gap-2 sm:gap-4">
        {/* Start endpoint — outside the track, hugging it from the left */}
        <div className="relative w-16 sm:w-20 shrink-0 h-11">
          <span className={`${ABOVE_LINE} inset-x-0 text-right text-[11px] font-medium text-gray-500`}>Referred</span>
          <span className={`${BELOW_LINE} inset-x-0 text-right text-xs font-medium text-gray-900`}>{formatDateMedium(referral_date)}</span>
        </div>

        {/* Track region — the NOCC label lives inside it, above the line */}
        <div className="relative flex-1 min-w-0 h-11">
          {noccPercent !== null && nocc_date && (
            <span
              className={`${ABOVE_LINE} text-[11px] text-gray-500 whitespace-nowrap`}
              style={noccLabelStyle}
            >
              {nocc_issued ? 'NOCC issued' : 'NOCC due'} {formatDateMedium(nocc_date)}
            </span>
          )}

          <div
            className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-2"
            role="img"
            aria-label={`Phase 2 timeline for ${merger_name}, from referral ${formatDateMedium(referral_date)} to determination ${formatDateMedium(end_of_determination_period)}`}
          >
            {/* Remaining track, with the stop indicator at the determination
                date. */}
            <div
              className="absolute inset-y-0 right-0 rounded-full bg-phase-2/25"
              style={{ left: todayPercent === null ? 0 : `calc(${todayPercent}% + ${TODAY_CUT_PX}px)` }}
            >
              <span className="absolute right-0.5 top-1/2 h-1 w-1 -translate-y-1/2 rounded-full bg-phase-2" />
            </div>

            {todayPercent !== null && (
              <>
                <div
                  className="absolute inset-y-0 left-0 rounded-full bg-phase-2"
                  style={{ width: `max(0px, calc(${todayPercent}% - ${TODAY_CUT_PX}px))` }}
                />
                <div
                  className="absolute top-1/2 h-5 w-1 rounded-full bg-phase-2"
                  style={{ left: `${todayPercent}%`, transform: 'translate(-50%, -50%)' }}
                  title="Today"
                />
              </>
            )}

            {noccPercent !== null && (
              <div
                className={`absolute top-1/2 h-2.5 w-2.5 rounded-full ring-2 ring-white ${nocc_issued ? 'bg-phase-2-dark' : 'bg-gray-400'}`}
                style={{ left: `${noccPercent}%`, transform: 'translate(-50%, -50%)' }}
                title={`${nocc_issued ? 'NOCC issued' : 'NOCC due'}: ${formatDateMedium(nocc_date)}`}
              />
            )}
          </div>
        </div>

        {/* End endpoint — outside the track, hugging it from the right */}
        <div className="relative w-16 sm:w-20 shrink-0 h-11">
          <span className={`${ABOVE_LINE} inset-x-0 text-left text-[11px] font-medium text-gray-500`}>Determination</span>
          <span className={`${BELOW_LINE} inset-x-0 text-left text-xs font-medium text-gray-900`}>{formatDateMedium(end_of_determination_period)}</span>
        </div>
      </div>
    </li>
  );
}

function Phase2Timeline({ matters }) {
  if (!matters || matters.length === 0) {
    return (
      <div className={`${CARD} p-6`}>
        <p className="text-gray-500 text-sm">No matters are currently in Phase 2.</p>
      </div>
    );
  }

  return (
    // Each row carries its own py-4, so the hover wash has the same room above
    // and below every matter, the first and last included. The card's
    // vertical padding is trimmed by those 16px to keep the content where a
    // p-5 sm:p-6 card would put it.
    <div className={`${CARD} px-5 py-1 sm:px-6 sm:py-2`}>
      <ul className="divide-y divide-surface-container-high">
        {matters.map((matter) => (
          <MatterBar key={matter.merger_id} matter={matter} />
        ))}
      </ul>
    </div>
  );
}

export default Phase2Timeline;
