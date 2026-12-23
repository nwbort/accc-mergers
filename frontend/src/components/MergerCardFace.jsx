import StatusGlyph from './StatusGlyph';
import WaiverBadge from './WaiverBadge';
import AppealBadge from './AppealBadge';
import JudicialReviewBadge from './JudicialReviewBadge';
import RefiledBadge from './RefiledBadge';
import MateriallyIncompleteBadge from './MateriallyIncompleteBadge';
import { resolveStatusDisplay } from '../utils/statusDisplay';
import { getOutcomeCardStyleFor } from '../constants/outcomeCard';

/**
 * What a merger card shows, after the Android app's MergerCard (ui/Common.kt):
 * the outcome leading as its Material shape (StatusGlyph) and in words (in
 * its colour, so the status reads without the shape), the
 * flags a matter carries riding on the same line so a flagged card is no
 * taller, then the name, then one line of identifiers and dates (`meta`, a
 * list of nodes joined with middots).
 *
 * The wrapper (a link, tinted with getOutcomeCardTint) belongs to the caller:
 * MergerListCard on /mergers, IndustryMergerGroups on the industry and party
 * pages. `trailing` sits at the end of the status line (the list's Track
 * button). `deep` says the wrapper is filled in the outcome's colour rather
 * than tinted (MergerGridCard), so the face's text and glyph take its ink.
 * `clampName` cuts the name to two lines with an ellipsis (MergerGridCard, a
 * grid whose cards should stay one height); the full name is on the detail page.
 * `tribunalDecision` (MergerGridCard) puts the gavel in the outcome's shape and
 * sets how the appeal ended as boldly as the outcome.
 * `compact` is the same face drawn smaller, its name on one line, for the
 * expanded rows on /industries; the caller leaves out `meta` and pads less.
 */
function MergerCardFace({ status, determination, hasConditions, appeal, flags = {}, name, Heading = 'h2', meta = [], trailing = null, deep = false, clampName = false, tribunalDecision = false, compact = false }) {
  const statusInput = { status, determination, hasConditions, appeal };
  const style = getOutcomeCardStyleFor(statusInput, { deep });
  const { displayText, showConditions, appealSuffix } = resolveStatusDisplay(statusInput);
  const parts = meta.filter(Boolean);
  return (
    <>
      <div className={`flex items-center ${compact ? 'gap-2' : 'gap-2.5'}`}>
        <StatusGlyph {...statusInput} decorative deep={deep} gavel={tribunalDecision} compact={compact} />
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5 gap-y-1">
          <span className={`${compact ? 'text-xs' : 'text-sm'} font-bold ${style.word}`}>
            {displayText}
            {showConditions && <span className="font-medium"> · with conditions</span>}
            {appealSuffix && <span className={tribunalDecision ? '' : 'font-medium'}> · {appealSuffix}</span>}
          </span>
          {flags.underAppeal && <AppealBadge solid />}
          {!flags.underAppeal && flags.appealOutcome && <AppealBadge solid outcome={flags.appealOutcome} />}
          {flags.underJudicialReview && <JudicialReviewBadge solid />}
          {flags.waiver && <WaiverBadge solid />}
          {flags.refiled && <RefiledBadge solid />}
          {flags.materiallyIncomplete && <MateriallyIncompleteBadge solid />}
        </div>
        {trailing}
      </div>
      <Heading
        className={`${compact ? 'mt-1 truncate text-sm' : 'mt-2.5 text-base'} font-semibold leading-snug tracking-tight ${style.name} ${clampName ? 'line-clamp-2' : ''}`}
      >
        {name}
      </Heading>
      {parts.length > 0 && (
        // Each part carries the dot after it rather than before, so a line
        // that wraps ends on a dot instead of starting with one.
        <p className={`mt-1.5 flex flex-wrap gap-x-1.5 text-xs ${style.meta}`}>
          {parts.map((part, i) => (
            <span key={i} className="inline-flex gap-x-1.5">
              {part}
              {i < parts.length - 1 && <span aria-hidden="true">·</span>}
            </span>
          ))}
        </p>
      )}
    </>
  );
}

export default MergerCardFace;
