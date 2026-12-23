import { useMemo, useState } from 'react';
import { Link } from 'react-router';
import IndustryTrackButton from './IndustryTrackButton';
import { useFetchData } from '../hooks/useFetchData';
import { matchIndustries } from '../utils/industrySearch';
import { industriesListFetch } from '../utils/pageData';
import { routePrefetch } from '../utils/prefetch';
import { industryPath } from '../utils/slug';
import { CARD, CARD_TITLE, STAT_TILE } from '../utils/classNames';

// One row of tiles on a wide screen; few enough on a phone that the mergers
// the reader searched for are still in sight below.
const INITIAL = 3;

const LEVEL_LABELS = { division: 'Whole sector', subdivision: 'Broad industry', group: 'Industry group' };

/**
 * The industries a merger-list search (or its industry filter) names, above
 * the mergers themselves, each linking to its page with its own Track button.
 * Nothing at all when none match, as for most searches: a company or a deal.
 *
 * Give it a `key` of the search, so a new one starts folded again.
 */
function IndustryMatches({ query, division }) {
  const [cacheKey, url] = industriesListFetch();
  // Fetched with the page rather than on the first search, so the tiles come
  // in with the results instead of pushing them down a moment later. Without
  // the file the list simply has no industries.
  const { data } = useFetchData(url, { cacheKey });
  const [expanded, setExpanded] = useState(false);
  const matches = useMemo(() => matchIndustries(data, query, division), [data, query, division]);

  if (!matches.length) return null;

  const shown = expanded ? matches : matches.slice(0, INITIAL);

  return (
    <section className={`${CARD} p-5 mb-6`} aria-labelledby="industry-matches">
      <div className="flex items-center justify-between gap-3 mb-3 min-h-9">
        <h2 id="industry-matches" className={`${CARD_TITLE} min-w-0 break-words`}>
          {query ? `Industries matching “${query.trim()}”` : 'Industry'}
        </h2>
        {matches.length > INITIAL && (
          <button
            type="button"
            onClick={() => setExpanded((open) => !open)}
            aria-expanded={expanded}
            className="press-morph flex-shrink-0 h-9 px-4 -mr-2 rounded-full text-sm font-semibold text-primary hover:bg-primary/[0.08] transition-colors"
          >
            {expanded ? 'Show fewer' : `Show all ${matches.length}`}
          </button>
        )}
      </div>
      <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map(({ code, name, level, merger_count: count }) => {
          const path = industryPath(code, name);
          return (
            <li key={code} className={`${STAT_TILE} flex items-center justify-between gap-3 px-4 py-3`}>
              <div className="min-w-0">
                <Link
                  to={path}
                  {...routePrefetch(path)}
                  className="text-sm font-semibold text-gray-900 hover:text-primary hover:underline"
                >
                  {name}
                </Link>
                <p className="text-xs text-gray-600 mt-0.5 tabular-nums">
                  {LEVEL_LABELS[level] && `${LEVEL_LABELS[level]} · `}
                  {count} merger{count === 1 ? '' : 's'}
                </p>
              </div>
              <IndustryTrackButton code={code} name={name} tone="tint" />
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default IndustryMatches;
