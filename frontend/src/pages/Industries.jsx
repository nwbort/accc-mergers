import { useState, Fragment } from 'react';
import { useSearchParams } from 'react-router';
import LoadingSpinner, { Spinner } from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import { IndustryTrackControl } from '../components/IndustryTrackButton';
import IndustryMergerGroups from '../components/IndustryMergerGroups';
import Treemap from '../components/Treemap';
import SearchInput from '../components/SearchInput';
import SegmentedToggle from '../components/SegmentedToggle';
import SEO from '../components/SEO';
import { useTracking } from '../context/TrackingContext';
import { dataCache } from '../utils/dataCache';
import { fetchIndustryNode } from '../utils/industryNode';
import { useFetchData } from '../hooks/useFetchData';
import { industryPath } from '../utils/slug';
import { CARD, SECTION_HEADING } from '../utils/classNames';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import { industriesListFetch } from '../utils/pageData';

// Title and description live in the shared table so this page and the
// build-time prerenderer emit the same <head>.
const PAGE_META = STATIC_PAGE_META['/industries'];

const SCROLL_THRESHOLD = 6; // Show scrollable container when industry has more than this many mergers

// The all / notifications / waivers toggle, kept in ?type= so a filtered view
// can be linked to. Each entry names the industries.json fields it reads.
const MATTER_TYPES = {
  all: { label: 'All', count: 'merger_count', total: 'total_mergers', noun: 'reviews' },
  notifications: { label: 'Notifications', count: 'notification_count', total: 'total_notifications', noun: 'notifications' },
  waivers: { label: 'Waivers', count: 'waiver_count', total: 'total_waivers', noun: 'waivers' },
};
const TYPE_OPTIONS = Object.entries(MATTER_TYPES).map(([value, { label }]) => ({ value, label }));

function matchesType(merger, type) {
  if (type === 'notifications') return !merger.is_waiver;
  if (type === 'waivers') return Boolean(merger.is_waiver);
  return true;
}

function Industries() {
  const [industriesListKey, industriesListUrl] = industriesListFetch();
  const { data: industriesData, loading, error } = useFetchData(industriesListUrl, { cacheKey: industriesListKey });
  const [searchParams, setSearchParams] = useSearchParams();
  // Read tracking state once here and hand each row's button a plain boolean,
  // rather than having every button subscribe to TrackingContext itself (each
  // subscription re-renders on *any* tracking change, merger or industry).
  // IndustryTrackControl is memoised, so on a toggle only the button whose
  // `tracked` flipped re-renders.
  const { isIndustryTracked, toggleIndustryTracking } = useTracking();
  const matterType = MATTER_TYPES[searchParams.get('type')] ? searchParams.get('type') : 'all';
  const typeConfig = MATTER_TYPES[matterType];
  const setMatterType = (value) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value === 'all') next.delete('type');
      else next.set('type', value);
      return next;
    }, { replace: true });
  };

  // Each industry with merger_count re-read for the selected type, so the
  // treemap, table and stats below all count the same thing. Industries with
  // nothing of that type drop out.
  const industries = (industriesData?.industries || [])
    .map((industry) => ({
      ...industry,
      merger_count: industry[typeConfig.count] ?? industry.merger_count,
    }))
    .filter((industry) => industry.merger_count > 0);

  // Sum of per-industry counts. Used only as the denominator for each
  // industry's "share" (so shares total 100%) — NOT as the headline total,
  // since a merger tagged to N industries is counted N times here.
  const sumOfIndustryCounts = industries.reduce((sum, i) => sum + i.merger_count, 0);
  // True count of distinct mergers, provided by the data pipeline. Falls back
  // to the (over-counted) sum for older cached payloads.
  const totalMergerReviews = industriesData?.[typeConfig.total] ?? sumOfIndustryCounts;

  const [industryMergersMap, setIndustryMergersMap] = useState(() => dataCache.get('industry-mergers-map') || {});
  const [loadingIndustries, setLoadingIndustries] = useState({});
  const [searchTerm, setSearchTerm] = useState('');
  const [expandedIndustry, setExpandedIndustry] = useState(null);

  const fetchIndustryMergers = async (code) => {
    // Check if already loaded
    if (industryMergersMap[code]) {
      return industryMergersMap[code];
    }

    // Check if already loading
    if (loadingIndustries[code]) {
      return null;
    }

    setLoadingIndustries(prev => ({ ...prev, [code]: true }));

    try {
      const node = await fetchIndustryNode(code);

      if (!node) throw new Error(`Failed to fetch industry ${code}`);

      const mergers = node.mergers || [];

      setIndustryMergersMap(prev => {
        const updated = { ...prev, [code]: mergers };
        dataCache.set('industry-mergers-map', updated);
        return updated;
      });

      return mergers;
    } catch (err) {
      console.error(`Failed to fetch industry ${code}:`, err);
      return [];
    } finally {
      setLoadingIndustries(prev => ({ ...prev, [code]: false }));
    }
  };

  const getMergersForIndustry = (code) => {
    // Return cached mergers if available
    return (industryMergersMap[code] || []).filter((m) => matchesType(m, matterType));
  };

  const filteredIndustries = industries
    .filter((industry) => {
      if (!searchTerm) return true;
      const term = searchTerm.toLowerCase();
      return (
        industry.name.toLowerCase().includes(term) ||
        industry.code.toLowerCase().includes(term)
      );
    })
    .sort((a, b) => b.merger_count - a.merger_count);

  // Largest merger count in the visible set. The share bars are scaled relative
  // to this (the top industry fills the bar, the rest are proportional to it)
  // rather than to an absolute 100%, since no single industry comes close.
  const maxShareCount = filteredIndustries.length
    ? Math.max(...filteredIndustries.map((i) => i.merger_count))
    : 0;

  const toggleIndustry = async (code, name) => {
    const key = `${code}-${name}`;

    if (expandedIndustry === key) {
      // Collapse
      setExpandedIndustry(null);
    } else {
      // Expand and fetch data if not already loaded
      setExpandedIndustry(key);
      if (!industryMergersMap[code]) {
        await fetchIndustryMergers(code);
      }
    }
  };

  if (loading) return <LoadingSpinner />;
  if (error) return <ErrorMessage error={error} />;

  return (
    <>
      <SEO
        title={PAGE_META.title}
        description={PAGE_META.description}
        url="/industries"
      />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
      {/* Header: title + compact summary stats */}
      <header className="mb-6 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl sm:text-4xl type-emphasized text-gray-900">
            Mergers by industry
          </h1>
          <p className="mt-1 text-sm text-gray-500 max-w-xl">
            Which sectors of the economy draw the most ACCC scrutiny.
          </p>
          <div className="mt-4">
            <SegmentedToggle
              ariaLabel="Matter type"
              options={TYPE_OPTIONS}
              value={matterType}
              onChange={setMatterType}
            />
          </div>
        </div>
        <div className="flex gap-6 shrink-0">
          {[
            { label: 'sectors', value: industries.length },
            { label: typeConfig.noun, value: totalMergerReviews },
            { label: 'avg / sector', value: industries.length > 0 ? (sumOfIndustryCounts / industries.length).toFixed(1) : 0 },
          ].map(({ label, value }) => (
            <div key={label}>
              <div className="text-2xl font-bold tracking-tight text-gray-900 tabular-nums">{value}</div>
              <div className="text-xs text-gray-500">{label}</div>
            </div>
          ))}
        </div>
      </header>

      {/* Industry heatmap */}
      <div className={`${CARD} p-5 mb-6`}>
        <Treemap
          items={industries}
          getKey={(ind) => ind.code}
          getPath={(ind) => industryPath(ind.code, ind.name)}
        />
      </div>

      {/* Search */}
      <div className={`${CARD} p-5 mb-6`}>
        <div className="flex items-baseline justify-between gap-3 mb-2">
          <label
            htmlFor="search"
            className={SECTION_HEADING}
          >
            Search industries
          </label>
          <p className={`${SECTION_HEADING} shrink-0`}>
            Showing {filteredIndustries.length} of {industries.length}
          </p>
        </div>
        <SearchInput
          id="search"
          placeholder="Search by industry name or code..."
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
        />
      </div>

      {/* Industries Table */}
      <div className="bg-white rounded-2xl shadow-card overflow-hidden">
        <table className="min-w-full divide-y divide-surface-container-high">
          <caption className="sr-only">
            {`Industry breakdown of Australian merger ${typeConfig.noun} by ANZSIC code, showing counts and each industry's share of all ${typeConfig.noun}`}
          </caption>
          <thead>
            <tr className="bg-surface-container-low">
              <th className={`px-4 sm:px-6 py-3.5 text-left ${SECTION_HEADING}`}>
                Industry name
              </th>
              <th className={`px-2 sm:px-6 py-3.5 text-left ${SECTION_HEADING}`}>
                Mergers<span className="hidden sm:inline"> &amp; share of all {typeConfig.noun}</span>
              </th>
              <th className="py-3.5 pr-4 sm:pr-6">
                <span className="sr-only">Track</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-surface-container-high">
            {filteredIndustries.map((industry) => {
              // Share of all mergers. A merger can sit in several industries,
              // so these intentionally sum to more than 100%.
              const percentage = totalMergerReviews > 0
                ? ((industry.merger_count / totalMergerReviews) * 100).toFixed(1)
                : '0.0';
              const key = `${industry.code}-${industry.name}`;
              const isExpanded = expandedIndustry === key;
              const industryMergers = getMergersForIndustry(industry.code);
              const isLoadingThisIndustry = loadingIndustries[industry.code];

              return (
                <Fragment key={industry.code}>
                  <tr
                    // The whole row is a pointer shortcut; the name is the
                    // button a keyboard or screen reader uses, so the Track
                    // button isn't nested inside another one.
                    className="hover:bg-gray-900/[0.04] cursor-pointer transition-colors"
                    onClick={() => toggleIndustry(industry.code, industry.name)}
                  >
                    <td className="px-4 sm:px-6 py-4 text-sm text-gray-900">
                      <button
                        type="button"
                        className="flex items-center text-left rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                        aria-expanded={isExpanded}
                        aria-controls={isExpanded ? `industry-details-${industry.code}` : undefined}
                      >
                        <svg
                          className={`w-4 h-4 mr-2.5 shrink-0 text-gray-500 transition-transform duration-200 ${
                            isExpanded ? 'transform rotate-90' : ''
                          }`}
                          fill="currentColor"
                          viewBox="0 0 20 20"
                          aria-hidden="true"
                        >
                          <path
                            fillRule="evenodd"
                            d="M7.293 14.707a1 1 0 010-1.414L10.586 10 7.293 6.707a1 1 0 011.414-1.414l4 4a1 1 0 010 1.414l-4 4a1 1 0 01-1.414 0z"
                            clipRule="evenodd"
                          />
                        </svg>
                        <span className="font-medium [overflow-wrap:anywhere]">{industry.name}</span>
                      </button>
                    </td>
                    <td className="px-2 sm:px-6 py-4 text-sm text-gray-500 sm:w-3/5">
                      <div className="flex items-center gap-3">
                        <span className="inline-flex items-center justify-center min-w-[2.25rem] px-2.5 py-1 rounded-lg text-xs font-semibold bg-primary/10 text-primary tabular-nums">
                          {industry.merger_count}
                        </span>
                        <div
                          className="hidden sm:block flex-1 bg-gray-100 rounded-full h-1.5 overflow-hidden"
                          role="progressbar"
                          aria-valuenow={parseFloat(percentage)}
                          aria-valuemin={0}
                          aria-valuemax={100}
                          aria-label={`${percentage}% of all ${typeConfig.noun}`}
                        >
                          <div
                            className="bg-primary h-1.5 rounded-full transition-all duration-300"
                            style={{ width: `${maxShareCount > 0 ? (industry.merger_count / maxShareCount) * 100 : 0}%` }}
                          />
                        </div>
                        <span className="hidden sm:inline text-xs tabular-nums font-medium text-gray-600 w-12 text-right">{percentage}%</span>
                      </div>
                    </td>
                    <td className="py-4 pr-4 sm:pr-6 text-right" onClick={(e) => e.stopPropagation()}>
                      <IndustryTrackControl
                        code={industry.code}
                        name={industry.name}
                        tracked={isIndustryTracked(industry.code)}
                        onToggle={toggleIndustryTracking}
                        compact
                      />
                    </td>
                  </tr>
                  {isExpanded && (
                    <tr id={`industry-details-${industry.code}`}>
                      {/* max-w-0 lets the long, non-wrapping merger titles truncate
                          instead of stretching the table past the viewport on mobile. */}
                      <td colSpan="3" className="px-6 py-5 bg-surface-container-low max-w-0">
                        <div className="space-y-2">
                          <p className={`${SECTION_HEADING} mb-3`}>
                            Mergers in this industry
                          </p>
                          {isLoadingThisIndustry ? (
                            <div className="flex items-center justify-center py-8" role="status">
                              <Spinner />
                              <span className="sr-only">Loading mergers...</span>
                            </div>
                          ) : industryMergers.length === 0 ? (
                            <p className="text-sm text-gray-500 py-4">No mergers found for this industry</p>
                          ) : (
                            <div className={industryMergers.length > SCROLL_THRESHOLD ? 'max-h-[400px] overflow-y-auto pr-2' : ''}>
                              <IndustryMergerGroups mergers={industryMergers} variant="compact" />
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      {filteredIndustries.length === 0 && (
        <div className="text-center py-16">
          <p className="text-gray-500 font-medium">No industries found</p>
          <p className="text-gray-500 text-sm mt-1">Try adjusting your search</p>
        </div>
      )}
    </div>
    </>
  );
}

export default Industries;
