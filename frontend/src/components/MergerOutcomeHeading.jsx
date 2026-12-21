import { BalanceIcon, GavelIcon } from '../icons';
import { UNDER_JUDICIAL_REVIEW_LABEL } from '../constants/judicialReview';
import { getOutcomeHeaderStyle } from '../constants/outcomeHeader';
import { OUTCOME_ICONS } from '../constants/outcomeIcons';
import { getHeaderStatus, getOutcomeText, getStageLabel } from '../utils/mergerOutcome';
import Phase2OddsReveal from './Phase2OddsReveal';
import WaiverBadge from './WaiverBadge';
import MateriallyIncompleteBadge from './MateriallyIncompleteBadge';

/**
 * The line above a merger's title, sitting on the colour-filled header block
 * the detail page paints around it. It states where the matter stands in the
 * register's own words — the outcome once it is decided, the status it is
 * sitting at until then. On a decided matter the deep fill behind it does the
 * shouting and the line inherits its white; on a live one the fill is a pale
 * tint and the line carries the status colour itself. Either way it stays a
 * small eyebrow rather than competing with the h1.
 *
 * The line carries two kinds of thing, and nothing on it is shrunk. What merely
 * qualifies the standing — a conditional clearance, the result of a concluded
 * appeal — is folded into its run of text, because those are part of what the
 * outcome is rather than notes about it. A live appeal is not a qualifier at
 * all: the ACCC's position still stands while the Tribunal looks at it, so the
 * matter is carrying two statuses at once, and the second is set exactly like
 * the first, gavel included. That holds whether the matter underneath is
 * decided or still running.
 */
function MergerOutcomeHeading({ merger }) {
  const headerStatus = getHeaderStatus(merger);
  if (!headerStatus) return null;

  const { label, decided } = headerStatus;
  const style = getOutcomeHeaderStyle(label);
  // Only decided outcomes have a glyph — a live matter has no result to
  // symbolise, and a made-up one would read as having got a result
  // (constants/outcomeIcons.js).
  const Icon = OUTCOME_ICONS[label] ?? null;

  const outcome = getOutcomeText(merger);

  // The phase rides on the same line, after a dot, rather than in a field of
  // its own further down the card.
  const stage = getStageLabel(merger);

  // min-h-6 holds the line at a chip's height whether or not it carries one, so
  // the title sits at the same place on a waiver and the notification it became.
  return (
    <p className={`flex items-center min-h-6 gap-x-4 gap-y-2 flex-wrap mb-2 text-xs sm:text-sm font-bold uppercase tracking-wider sm:tracking-widest ${style.heading}`}>
      {/* Wraps as a line of text would, so a long status and stage on a
          phone break between words rather than into two columns. */}
      <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        {Icon && <Icon className="w-3.5 h-3.5 flex-shrink-0" aria-hidden="true" />}
        {/* Without this the line reads as a bare adjective ahead of the merger's
            name. A determination and a live status are different claims, so they
            are not introduced with the same word. */}
        <span className="sr-only">{decided ? 'Outcome:' : 'Status:'}</span>
        {/* The press-and-hold phase 2 odds sit on the live status, which is what
            this line now carries; the wrapper is inert for every other matter. */}
        <Phase2OddsReveal merger={merger}>
          <span>{outcome}</span>
        </Phase2OddsReveal>
        {stage && (
          <>
            <span aria-hidden="true">·</span>
            <span>{stage}</span>
          </>
        )}
      </span>
      {/* A live appeal is a status in its own right, not a qualifier: the ACCC's
          position stands, and the Tribunal's is a second thing the matter is
          carrying. So it is set like the status beside it rather than shrunk
          into a chip. */}
      {merger.under_appeal && (
        <span className="inline-flex items-center gap-2">
          {/* The gavel is the appeal's own glyph, worn wherever it appears —
              here and on the list card's badge — the way a tick belongs to an
              approval. It also does the separating a status set in the same
              type as the one beside it would otherwise need, including where
              that one is a live status carrying no glyph of its own.

              A shade larger than the outcome glyph beside it: the gavel sits on
              the diagonal with white space in its box, so at a matching w-3.5 it
              reads lighter than the tick or cross it is paired with. */}
          <GavelIcon className="w-4 h-4 flex-shrink-0" aria-hidden="true" />
          <span>Under appeal</span>
        </span>
      )}
      {/* A live Federal Court judicial review is the same kind of thing: a
          second status the matter carries while the court looks at the ACCC's
          decision, set the same way and wearing the balance scale that is the
          review's own glyph (JudicialReviewBadge), sized to match the gavel. */}
      {merger.under_judicial_review && (
        <span className="inline-flex items-center gap-2">
          <BalanceIcon className="w-4 h-4 flex-shrink-0" aria-hidden="true" />
          <span>{UNDER_JUDICIAL_REVIEW_LABEL}</span>
        </span>
      )}
      {/* A type flag rather than a status, so — unlike the outcome and the
          appeal above — it wears a chip rather than being set in the line's
          own type. Solid so it reads the same badge as everywhere else on the
          site (merger list, Commentary, industry cards), and because that
          form fills its own box rather than relying on the fill it sits on. */}
      {merger.is_waiver && <WaiverBadge solid />}
      {merger.materially_incomplete && <MateriallyIncompleteBadge solid />}
    </p>
  );
}

export default MergerOutcomeHeading;
