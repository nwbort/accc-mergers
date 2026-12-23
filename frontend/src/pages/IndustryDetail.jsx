import { useState, useMemo } from 'react';
import { Link } from 'react-router';
import { ChevronRightIcon } from '../icons';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorCard from '../components/ErrorCard';
import IndustryMergerGroups from '../components/IndustryMergerGroups';
import PhaseDurationComparison from '../components/PhaseDurationComparison';
import SearchInput from '../components/SearchInput';
import SEO from '../components/SEO';
import TrackButton from '../components/TrackButton';
import Breadcrumb from '../components/Breadcrumb';
import DetailStatGrid from '../components/DetailStatGrid';
import { API_ENDPOINTS } from '../config';
import { useFetchData } from '../hooks/useFetchData';
import { useDecodedParam } from '../hooks/useDecodedParam';
import { useTracking } from '../context/TrackingContext';
import { industryPath } from '../utils/slug';
import { readIndustryNode } from '../utils/industryNode';
import { industryMeta } from '../utils/pageMeta';
import { MERGER_STATUS, PHASES } from '../constants/mergerStatus';
import { CARD, SECTION_HEADING, CARD_TITLE } from '../utils/classNames';
import { DASHBOARD_STATS_KEY, industryDivisionFetch, industriesListFetch } from '../utils/pageData';

function IndustryDetail() {
  const decodedCode = useDecodedParam('code');

  // One fetch for the whole ANZSIC division this node sits in — it carries
  // every node under that division, so the parent comparison below costs no
  // second request. See utils/industryDivision.js for why the files are cut
  // that way, and utils/industryNode.js for the unpacking.
  const [divisionKey, divisionUrl] = industryDivisionFetch(decodedCode);
  const { data: division, loading, error } = useFetchData(divisionUrl, { cacheKey: divisionKey });
  const data = useMemo(
    () => readIndustryNode(division, decodedCode),
    [division, decodedCode]
  );

  // The industries list is only a fallback for the display name on older
  // payloads — the detail file now carries its own name. A failure here
  // shouldn't block the page.
  const [industriesListKey, industriesListUrl] = industriesListFetch();
  const { data: industriesData } = useFetchData(industriesListUrl, { cacheKey: industriesListKey });
  const industries = industriesData?.industries || null;

  // Parent industry, for comparing Phase 1 durations against the next level
  // up. A node's parent is always in the same division file, so this is a read
  // rather than a fetch.
  const parentCode = data?.parent?.code;
  const parentData = useMemo(
    () => (parentCode ? readIndustryNode(division, parentCode) : null),
    [division, parentCode]
  );

  // Overall all-industries figures (shared cache with the dashboard). Fetched
  // for every level so each industry can be compared against the market as a
  // whole, not just against its immediate parent.
  const { data: statsData } = useFetchData(
    data ? API_ENDPOINTS.stats : null,
    data ? { cacheKey: DASHBOARD_STATS_KEY } : {}
  );

  const { isIndustryTracked, toggleIndustryTracking } = useTracking();

  // Local free-text filter for the merger list on this page; reset when
  // navigating to another industry.
  const [mergerSearch, setMergerSearch] = useState('');
  const [prevCode, setPrevCode] = useState(decodedCode);
  if (prevCode !== decodedCode) {
    setPrevCode(decodedCode);
    if (mergerSearch) setMergerSearch('');
  }

  const trimmedSearch = mergerSearch.trim().toLowerCase();
  const filteredMergers = useMemo(() => {
    const allMergers = data?.mergers || [];
    if (!trimmedSearch) return allMergers;
    return allMergers.filter((m) =>
      (m.merger_name || '').toLowerCase().includes(trimmedSearch) ||
      (m.status || '').toLowerCase().includes(trimmedSearch) ||
      (m.determination || '').toLowerCase().includes(trimmedSearch)
    );
  }, [data?.mergers, trimmedSearch]);

  // A code that isn't an industry can fail either way: its division file may
  // not exist at all (junk code → the orphan file, which is empty), or the file
  // loads and simply has no such node. Both are "not found" to the reader.
  const isNotFound = error === 'HTTP 404' || (!error && !loading && !data);

  if (loading) return <LoadingSpinner />;

  if (error || isNotFound) {
    return (
      <ErrorCard
        title={isNotFound ? 'Industry not found' : 'Error loading industry'}
        message={isNotFound
          ? `We couldn't find an industry with code "${decodedCode}".`
          : error
        }
        backTo="/industries"
        backLabel="Back to industries"
      />
    );
  }

  // Built by the same helper the build-time prerenderer uses, so the raw HTML
  // crawlers read and the head React renders here cannot drift apart. The name
  // prefers the detail file, then the index, then the bare code.
  const indexName = industries ? industries.find((i) => i.code === decodedCode)?.name : null;
  const meta = industryMeta(data, decodedCode, indexName);
  const industryName = meta.name;

  const following = isIndustryTracked(decodedCode);

  const levelLabel = meta.levelLabel;
  const ancestors = data.ancestors || [];
  const children = data.children || [];

  const mergers = data.mergers || [];

  // Per-industry stat breakdown (generated by the data pipeline). Fall back to
  // deriving the counts from the merger list if an older payload is cached.
  const phase2Count = data.phase_2_count ?? mergers.filter((m) => m.phase === PHASES.PHASE_2).length;
  const waiverCount = data.waiver_count ?? mergers.filter((m) => m.is_waiver).length;
  const activeCount = data.active_count ?? mergers.filter(
    (m) => m.status === MERGER_STATUS.UNDER_ASSESSMENT || m.status === MERGER_STATUS.ASSESSMENT_SUSPENDED
  ).length;

  // Phase 1 duration stats, mirroring the dashboard. May be absent when the
  // industry has no completed Phase 1 reviews (e.g. waivers only). These are
  // surfaced visually via PhaseDurationComparison (vs the parent industry)
  // rather than as flat stat cards.
  const duration = data.phase_duration;
  // Baselines to compare this industry's durations against: its parent in the
  // ANZSIC hierarchy (when it has one) and the overall all-industries figures.
  // Divisions (no parent) show one baseline line; deeper levels show two.
  const comparisons = [];
  if (parentCode && parentData?.phase_duration) {
    comparisons.push({
      name: data.parent?.name || 'Parent industry',
      duration: parentData.phase_duration,
    });
  }
  if (statsData?.phase_duration) {
    comparisons.push({ name: 'All industries', duration: statsData.phase_duration });
  }

  // Waiver duration (notification → determination) with the same baselines,
  // shown as a second chart alongside Phase 1. Absent when the industry has no
  // completed waivers.
  const waiverDuration = data.waiver_duration;
  const waiverComparisons = [];
  if (parentCode && parentData?.waiver_duration) {
    waiverComparisons.push({
      name: data.parent?.name || 'Parent industry',
      duration: parentData.waiver_duration,
    });
  }
  if (statsData?.waiver_duration?.average_business_days != null) {
    waiverComparisons.push({ name: 'All industries', duration: statsData.waiver_duration });
  }

  const statCards = [
    { label: 'Total reviews', value: mergers.length },
    { label: 'Phase 2 reviews', value: phase2Count },
    { label: 'Waivers', value: waiverCount },
    { label: 'Under assessment', value: activeCount },
  ];

  return (
    <>
      <SEO
        title={meta.title}
        description={meta.description}
        url={meta.path}
        structuredData={meta.structuredData}
      />
      <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        {/* Breadcrumb: Industries → division → … → current node */}
        <Breadcrumb
          ariaLabel="Industry hierarchy"
          items={[
            { label: 'Industries', to: '/industries' },
            ...ancestors.map((a) => ({ label: a.name, to: industryPath(a.code, a.name) })),
            { label: industryName },
          ]}
        />

        <div className={`${CARD} p-6 mb-6 card-accent`}>
          <div className="pt-1 flex items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl sm:text-3xl type-emphasized text-gray-900">
                {industryName}
              </h1>
              <p className="text-sm text-gray-500 mt-1">
                ANZSIC {levelLabel ? `${levelLabel.toLowerCase()} ` : 'code: '}{decodedCode} · {mergers.length} merger{mergers.length !== 1 ? 's' : ''}
              </p>
            </div>
            <TrackButton
              active={following}
              onClick={() => toggleIndustryTracking(decodedCode, industryName)}
              activeLabel="Following"
              inactiveLabel="Follow"
              activeAriaLabel="Stop following this industry"
              inactiveAriaLabel="Follow this industry for new filings and determinations"
              title="Get notified when a new merger is filed or a determination is published in this industry"
            />
          </div>
          {/* Below the heading row rather than beside the Follow button, so it
              spans the card. Same text and classes as prerender.js's
              industryBody (DETAIL_SUMMARY). */}
          {meta.summary && (
            <p className="text-sm text-gray-600 mt-3 leading-relaxed">{meta.summary}</p>
          )}
        </div>

        {mergers.length > 0 && <DetailStatGrid statCards={statCards} />}

        {/* Phase 1 duration, shown visually against the parent industry. */}
        {mergers.length > 0 && duration?.average_business_days != null && (
          <div className="mb-6">
            <PhaseDurationComparison
              duration={duration}
              comparisons={comparisons}
            />
          </div>
        )}

        {/* Waiver duration, shown the same way for industries with waivers. */}
        {mergers.length > 0 && waiverDuration?.average_business_days != null && (
          <div className="mb-6">
            <PhaseDurationComparison
              title="Waiver duration"
              duration={waiverDuration}
              comparisons={waiverComparisons}
            />
          </div>
        )}

        {/* Sub-industries: children one level down, for drilling into the tree. */}
        {children.length > 0 && (
          <div className={`${CARD} p-6 mb-6`}>
            <h2 className={`${CARD_TITLE} mb-3`}>
              Sub-industries
            </h2>
            <ul className="divide-y divide-surface-container-high">
              {children.map((child) => (
                <li key={child.code}>
                  <Link
                    to={industryPath(child.code, child.name)}
                    className="flex items-center justify-between gap-3 py-2.5 group"
                  >
                    <span className="text-sm text-gray-900 group-hover:text-primary transition-colors">
                      <span className="text-gray-500 tabular-nums mr-2">{child.code}</span>
                      {child.name}
                    </span>
                    <span className="flex items-center gap-2 shrink-0">
                      <span className="inline-flex items-center justify-center min-w-[2.25rem] px-2.5 py-1 rounded-lg text-xs font-semibold bg-primary/10 text-primary tabular-nums">
                        {child.merger_count ?? 0}
                      </span>
                      <ChevronRightIcon className="w-3 h-3 text-gray-300 group-hover:text-primary transition-colors" aria-hidden="true" />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}

        {mergers.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 mb-3">
            <h2 className={SECTION_HEADING}>
              Mergers in this industry
            </h2>
            {mergers.length > 5 && (
              <p className={`${SECTION_HEADING} shrink-0`}>
                Showing {filteredMergers.length} of {mergers.length}
              </p>
            )}
          </div>
        )}

        {/* Free-text filter for the merger list, worth showing only once the
            list is long enough to be awkward to scan by eye. */}
        {mergers.length > 5 && (
          <SearchInput
            ariaLabel="Search mergers in this industry"
            placeholder="Search mergers in this industry..."
            value={mergerSearch}
            onChange={(e) => setMergerSearch(e.target.value)}
            className="mb-4"
          />
        )}

        <IndustryMergerGroups mergers={filteredMergers} variant="full" />

        {mergers.length > 0 && filteredMergers.length === 0 && (
          <div className="text-center py-12">
            <p className="text-gray-500 font-medium">No mergers match &ldquo;{mergerSearch.trim()}&rdquo;</p>
          </div>
        )}

        {mergers.length === 0 && (
          <div className="text-center py-16">
            <p className="text-gray-500 font-medium">No mergers found for this industry</p>
            {children.length > 0 && (
              <p className="text-gray-500 text-sm mt-1">
                Browse the sub-industries above to find merger activity.
              </p>
            )}
          </div>
        )}
      </div>
    </>
  );
}

export default IndustryDetail;
