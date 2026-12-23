import { useState, useEffect, useLayoutEffect, useMemo, useRef, useCallback } from 'react';
import { ArrowDownwardIcon, CloseIcon, SearchIcon, TableIcon, TuneIcon, ViewAgendaIcon } from '../icons';
import { useSearchParams, useNavigate, useLocation, useNavigationType } from 'react-router';
import { mergerPath } from '../utils/slug';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import MergerListCard from '../components/MergerListCard';
import MergerListTable from '../components/MergerListTable';
import DateRangeFilter from '../components/DateRangeFilter';
import IndustryMatches from '../components/IndustryMatches';
import SEO from '../components/SEO';
import { useFetchData } from '../hooks/useFetchData';
import { useTracking } from '../context/TrackingContext';
import { buildSearchIndex } from '../utils/searchIndex';
import {
  FILTER_PARAMS, activeFilterTests, applyFilters, dateRangeFrom, filterOptions,
} from '../utils/mergerFilters';
import { buildTimeline, dayOf, quickRanges } from '../utils/dateTimeline';
import { australianToday, toDateString } from '../utils/dates';
import { loadListPosition, saveListPosition } from '../utils/mergerListPosition';
import { loadListView, saveListView } from '../utils/mergerListView';
import { CARD, SECTION_HEADING } from '../utils/classNames';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import { DEFAULT_SORT, SORT_FIELDS, SORT_FIELDS_BY_VALUE, normaliseSort, splitSort, sortMergers } from '../utils/mergerSort';
import { mergersListFetch } from '../utils/pageData';
import SwitchTrack from '../components/SwitchTrack';

// Title and description live in the shared table so this page and the
// build-time prerenderer emit the same <head>.
const PAGE_META = STATIC_PAGE_META['/mergers'];

const SEARCH_DEBOUNCE_MS = 300;
const PAGE_SIZE = 50;
// Stable empty list while loading, so memos keyed on it don't churn.
const NO_MERGERS = [];

// Whether this document has shown the list before — see restoredPosition.
let listShownThisDocument = false;

// A filled field in the search box's tone, that takes the secondary
// container while set (as the switches beside it do when on). Its bottom edge
// is the `outline` active indicator TEXT_FIELD carries, for the same reason:
// the fill alone doesn't mark out the field at 3:1 (WCAG 1.4.11).
const SELECT_CLASSES = 'w-full h-12 px-4 rounded-t-lg border-b border-outline text-sm focus:outline-none focus:border-primary focus-visible:ring-2 focus-visible:ring-primary transition-colors appearance-none';

const withCount = (label, count) => `${label} (${count})`;

// A filter select: highlighted while set, each option carrying its count.
function FilterSelect({ id, label, value, allLabel, options, onChange }) {
  return (
    <div>
      <label htmlFor={id} className={`block ${SECTION_HEADING} mb-2`}>
        {label}
      </label>
      <select
        id={id}
        className={`${SELECT_CLASSES} ${value ? 'bg-secondary-container text-on-secondary-container font-semibold' : 'bg-surface-container-high text-gray-700 hover:bg-surface-container-highest'}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">{allLabel}</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.count === undefined ? o.label : withCount(o.label, o.count)}
          </option>
        ))}
        {/* A shared link can name a value the data no longer has (a year
            with nothing left in it, say). Keep it selectable so the select
            still says what is being applied. */}
        {value && !options.some((o) => o.value === value) && (
          <option value={value}>{value}</option>
        )}
      </select>
    </div>
  );
}

// An on/off filter, styled as a switch.
function FilterSwitch({ heading, label, checked, onToggle }) {
  return (
    <div>
      <p className={`${SECTION_HEADING} mb-2`} aria-hidden="true">{heading}</p>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={onToggle}
        className={`group flex items-center justify-between gap-3 w-full h-12 px-4 rounded-lg text-sm transition-all ${
          checked
            ? 'bg-secondary-container text-on-secondary-container'
            : 'bg-surface-container-high text-gray-700 hover:bg-surface-container-highest'
        }`}
      >
        <SwitchTrack checked={checked} className="order-2" />
        <span className="font-medium">{label}</span>
      </button>
    </div>
  );
}

function Mergers() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const navigationType = useNavigationType();
  const listRef = useRef(null);

  // The whole list is one file (~110 KB gzipped). useFetchData shares it with
  // the command palette through dataCache and keeps it fresh in the
  // background.
  const [listCacheKey, listUrl] = mergersListFetch();
  const { data, loading, error } = useFetchData(listUrl, { cacheKey: listCacheKey });
  const mergers = data?.mergers ?? NO_MERGERS;
  const searchIndex = useMemo(() => buildSearchIndex(mergers), [mergers]);

  // Every filter is derived directly from the URL (source of truth), the
  // search included. searchTerm is only what the box shows: it runs ahead of
  // the URL while the reader types, and is written there once they pause (see
  // below), since each URL change re-renders the whole list.
  const urlSearch = searchParams.get('q') || '';
  const [searchTerm, setSearchTerm] = useState(urlSearch);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const { isTracked, toggleTracking } = useTracking();

  const paramString = searchParams.toString();
  // 'all' was the phase and status selects' old "no filter" value; old links
  // still carry it.
  const unlessAll = (value) => (value && value !== 'all' ? value : '');
  const phaseFilter = unlessAll(searchParams.get('phase'));
  const statusFilter = unlessAll(searchParams.get('status'));
  const fromParam = searchParams.get('from') || '';
  const toParam = searchParams.get('to') || '';
  const dateRange = dateRangeFrom(fromParam, toParam);
  const industryFilter = searchParams.get('industry') || '';
  const conditionsOnly = searchParams.get('conditions') === 'true';
  const trackedOnly = searchParams.get('tracked') === 'true';
  // An unrecognised ?sort= folds back to the default, so the select and the
  // direction labels always describe the order actually applied.
  const sortBy = normaliseSort(searchParams.get('sort') || DEFAULT_SORT);
  const { field: sortField, dir: sortDir } = splitSort(sortBy);
  const directionLabels = SORT_FIELDS_BY_VALUE[sortField];
  // Cards or table: the reader's own preference, kept in localStorage rather
  // than the URL (see utils/mergerListView.js).
  const [listView, setListView] = useState(loadListView);
  const tableView = listView === 'table';

  // Coming back to the list — Back, or the detail page's "Back to all
  // mergers" — puts the reader where they were: as many pages showing, at
  // the same scroll offset. Read once, on mount. Loading the page also counts
  // as a POP, but that is an arrival rather than a return, so a POP only
  // restores once the list has already been shown in this document.
  const [restoredPosition] = useState(() => (
    (navigationType === 'POP' && listShownThisDocument) || location.state?.restoreListPosition
      ? loadListPosition(paramString)
      : null
  ));
  useEffect(() => {
    listShownThisDocument = true;
  }, []);
  const [page, setPage] = useState(() => restoredPosition?.page ?? 1);
  const [selectedIndex, setSelectedIndex] = useState(-1);

  // Back to the first page, and no keyboard selection, whenever what the list
  // holds or its order changes. Keyed on the inputs rather than on the
  // filtered array, so tracking a merger or a background data refresh leaves
  // the reader where they are.
  const listKey = [urlSearch, ...FILTER_PARAMS.map((k) => searchParams.get(k)), sortBy].join('\u0000');
  const [pagedListKey, setPagedListKey] = useState(listKey);
  if (pagedListKey !== listKey) {
    setPagedListKey(listKey);
    setPage(1);
    setSelectedIndex(-1);
  }

  useEffect(() => {
    try {
      sessionStorage.setItem('mergers_filter_params', paramString);
    } catch {
      // Restricted storage: filter state still lives in the URL.
    }
  }, [paramString]);

  // Every change to the URL goes through here and carries what is in the
  // search box with it, so picking a filter mid-word doesn't lose the word.
  // replace: true avoids pushing a history entry per change, so Back doesn't
  // have to walk through every intermediate filter state.
  const writtenSearch = useRef(urlSearch);
  const updateParams = useCallback((change, search = searchTerm) => {
    const params = new URLSearchParams(searchParams);
    if (search) params.set('q', search);
    else params.delete('q');
    change?.(params);
    writtenSearch.current = search;
    setSearchParams(params, { replace: true });
  }, [searchParams, setSearchParams, searchTerm]);

  // The box follows the URL when something else changes it (Back, or a link to
  // the list), but not when the change is this page's own write arriving:
  // the reader may have typed more since.
  useEffect(() => {
    if (urlSearch !== writtenSearch.current) {
      writtenSearch.current = urlSearch;
      setSearchTerm(urlSearch);
    }
  }, [urlSearch]);

  // Search once the reader pauses.
  useEffect(() => {
    if (searchTerm === urlSearch) return undefined;
    const timer = setTimeout(() => updateParams(), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [searchTerm, urlSearch, updateParams]);

  // Auto-open the filter panel on desktop when the page is loaded with active filters
  // (e.g. arriving from a shared link). Run once on mount only.
  useEffect(() => {
    const hasActiveFilters = FILTER_PARAMS.some((k) => searchParams.get(k) && searchParams.get(k) !== 'all');
    if (hasActiveFilters && window.matchMedia('(min-width: 768px)').matches) {
      setFiltersOpen(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Remember the position as the reader scrolls and pages. A layout effect so
  // the last save on leaving runs before the list's DOM is removed — once it
  // is, the browser clamps scrollY to the next page's (shorter) height.
  const positionRef = useRef({ params: paramString, page });
  useLayoutEffect(() => {
    positionRef.current = { params: paramString, page };
  }, [paramString, page]);
  useLayoutEffect(() => {
    let frame = 0;
    const save = () => {
      const { params, page: p } = positionRef.current;
      saveListPosition(params, p, window.scrollY);
    };
    const onScroll = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        save();
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(frame);
      save();
    };
  }, []);

  // Scroll back to the saved offset once the list it was measured on is
  // rendered. In a frame, so it lands after ScrollToTop's reset to the top.
  const restoredRef = useRef(false);
  const listReady = mergers.length > 0;
  useEffect(() => {
    if (!restoredPosition || restoredRef.current || !listReady) return undefined;
    const frame = requestAnimationFrame(() => {
      restoredRef.current = true;
      window.scrollTo(0, restoredPosition.y);
    });
    return () => cancelAnimationFrame(frame);
  }, [restoredPosition, listReady]);

  const updateParam = (key, value, defaultValue = '') => updateParams((params) => {
    if (value && value !== defaultValue) {
      params.set(key, value);
    } else {
      params.delete(key);
    }
  });

  // The date range is two params that always change together.
  const setDateRange = (range) => updateParams((params) => {
    params.delete('from');
    params.delete('to');
    if (range) {
      if (range.from !== '0000-01-01') params.set('from', range.from);
      if (range.to !== '9999-12-31') params.set('to', range.to);
    }
  });

  const setSort = (field, dir) => updateParam('sort', `${field}-${dir}`, DEFAULT_SORT);

  // Picking a field keeps the direction when it is already the sort, and
  // otherwise starts from that field's natural direction; the table headers
  // flip the direction when clicked again, as sortable headers do.
  const sortByColumn = (field) => {
    if (field === sortField) setSort(field, sortDir === 'asc' ? 'desc' : 'asc');
    else setSort(field, SORT_FIELDS_BY_VALUE[field].defaultDir);
  };

  const activeFilterCount = [
    phaseFilter, statusFilter, dateRange, industryFilter, conditionsOnly, trackedOnly,
  ].filter(Boolean).length;

  const filterTests = useMemo(
    () => activeFilterTests(
      {
        q: urlSearch,
        phase: phaseFilter,
        status: statusFilter,
        from: fromParam,
        to: toParam,
        industry: industryFilter,
        conditions: conditionsOnly ? 'true' : '',
        tracked: trackedOnly ? 'true' : '',
      },
      { isTracked, searchIndex },
    ),
    [urlSearch, phaseFilter, statusFilter, fromParam, toParam, industryFilter, conditionsOnly, trackedOnly, isTracked, searchIndex]
  );

  const filteredMergers = useMemo(() => applyFilters(mergers, filterTests), [mergers, filterTests]);

  // Sorted mergers — separate memo so changing sort order only re-sorts,
  // not re-filters. sortMergers spreads its input so the original is not mutated.
  const sortedMergers = useMemo(
    () => sortMergers(filteredMergers, sortBy),
    [filteredMergers, sortBy]
  );

  // The date filter's axis runs from the first notification on the register
  // to today (in Australia, where the register's dates are).
  const dateAxis = useMemo(() => {
    let first = null;
    for (const m of mergers) {
      const d = dayOf(m.effective_notification_datetime);
      if (d && (!first || d < first)) first = d;
    }
    if (!first) return null;
    const today = toDateString(australianToday());
    return { timeline: buildTimeline(first, today), ranges: quickRanges(first, today) };
  }, [mergers]);

  // Each select's options and counts. Only worked out while the panel is open.
  const options = useMemo(
    () => (filtersOpen ? filterOptions(mergers, filterTests, dateAxis ?? {}) : null),
    [filtersOpen, mergers, filterTests, dateAxis]
  );

  // Paginated slice of sorted results
  const visibleMergers = sortedMergers.slice(0, page * PAGE_SIZE);
  const hasMore = visibleMergers.length < sortedMergers.length;

  // Sentinel element watched by IntersectionObserver to trigger the next page
  const sentinelRef = useRef(null);

  useEffect(() => {
    if (!hasMore) return undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting) {
          setPage((p) => p + 1);
        }
      },
      { rootMargin: '200px' }
    );
    const el = sentinelRef.current;
    if (el) observer.observe(el);
    return () => observer.disconnect();
  }, [hasMore]);

  // j/k/Enter keyboard navigation for the merger list
  const handleListKeyDown = useCallback((e) => {
    const tag = e.target.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target.isContentEditable) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    if (e.key === 'j') {
      e.preventDefault();
      setSelectedIndex((prev) => {
        const next = Math.min(prev + 1, visibleMergers.length - 1);
        const el = listRef.current?.querySelector(`[data-merger-index="${next}"]`);
        el?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        return next;
      });
    } else if (e.key === 'k') {
      e.preventDefault();
      setSelectedIndex((prev) => {
        const next = Math.max(prev - 1, 0);
        const el = listRef.current?.querySelector(`[data-merger-index="${next}"]`);
        el?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        return next;
      });
    } else if (e.key === 'Enter' && selectedIndex >= 0 && selectedIndex < visibleMergers.length) {
      e.preventDefault();
      navigate(mergerPath(visibleMergers[selectedIndex].merger_id, visibleMergers[selectedIndex].merger_name));
    }
  }, [visibleMergers, selectedIndex, navigate]);

  useEffect(() => {
    window.addEventListener('keydown', handleListKeyDown);
    return () => window.removeEventListener('keydown', handleListKeyDown);
  }, [handleListKeyDown]);

  if (loading) return <LoadingSpinner />;
  if (error) return <ErrorMessage error={error} />;

  return (
    <>
      <SEO
        title={PAGE_META.title}
        description={PAGE_META.description}
        url="/mergers"
      />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        {/* The page leads straight into content, so the document's h1 is
            visually hidden rather than dropped: it names the page for screen
            readers and keeps the heading outline starting at level 1. */}
        <h1 className="sr-only">Mergers</h1>

        {/* Search & Filters */}
        <div className={`${CARD} p-5 mb-6`}>
          {/* Search row with filter toggle */}
          <div className="flex gap-3">
            <div className="flex-1 relative">
              <SearchIcon className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-600" aria-hidden="true" />
              <input
                type="text"
                id="search"
                className={`w-full h-12 pl-11 bg-surface-container-high border border-transparent rounded-full text-sm placeholder:text-gray-500 hover:bg-surface-container-highest focus:ring-2 focus:ring-primary focus:bg-white transition-all ${
                  searchTerm ? 'pr-10' : 'pr-3'
                }`}
                placeholder="Search mergers, companies, or industries..."
                aria-label="Search mergers, companies, or industries"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
              {searchTerm && (
                <button
                  onClick={() => {
                    setSearchTerm('');
                    updateParams(null, '');
                  }}
                  // right-2 + p-1 pads the 16px glyph out to a 24px hit area
                  // (WCAG 2.5.8) while leaving it where it was.
                  className="absolute right-2 top-1/2 -translate-y-1/2 inline-flex h-8 w-8 items-center justify-center rounded-full text-gray-600 hover:bg-gray-900/[0.08] transition-colors"
                  aria-label="Clear search"
                  type="button"
                >
                  <CloseIcon className="h-4 w-4" aria-hidden="true" />
                </button>
              )}
            </div>
            <button
              onClick={() => setFiltersOpen(!filtersOpen)}
              className={`press-morph flex items-center gap-2 h-12 px-5 rounded-full text-sm font-semibold ${
                filtersOpen || activeFilterCount > 0
                  ? 'bg-primary text-white'
                  : 'bg-secondary-container text-on-secondary-container hover:shadow-card-hover'
              }`}
              aria-label="Toggle filters"
              aria-expanded={filtersOpen}
            >
              <span className="relative">
                <TuneIcon className="h-4 w-4" aria-hidden="true" />
                {activeFilterCount > 0 && (
                  <span className="absolute -top-1.5 -right-1.5 text-[10px] font-bold text-white leading-none">
                    {activeFilterCount}
                  </span>
                )}
              </span>
              <span className="hidden sm:inline">Filters</span>
            </button>
          </div>

          {/* Collapsible filter panel. Each count is what picking that option
              would leave, given the search and the other filters. */}
          {filtersOpen && options && (
            <div className="mt-5 animate-fade-in">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                <FilterSelect
                  id="phase"
                  label="Phase"
                  value={phaseFilter}
                  allLabel="All phases"
                  options={options.phase}
                  onChange={(v) => updateParam('phase', v)}
                />
                <FilterSelect
                  id="status"
                  label="Status"
                  value={statusFilter}
                  allLabel="All statuses"
                  options={options.status}
                  onChange={(v) => updateParam('status', v)}
                />
                <FilterSelect
                  id="industry"
                  label="Industry"
                  value={industryFilter}
                  allLabel="All industries"
                  options={options.industry}
                  onChange={(v) => updateParam('industry', v)}
                />
                <FilterSwitch
                  heading="Conditions"
                  label={withCount('Approved with conditions', options.conditions)}
                  checked={conditionsOnly}
                  onToggle={() => updateParam('conditions', conditionsOnly ? '' : 'true')}
                />
                <FilterSwitch
                  heading="Tracked"
                  label="Tracked mergers only"
                  checked={trackedOnly}
                  onToggle={() => updateParam('tracked', trackedOnly ? '' : 'true')}
                />
              </div>
              {dateAxis && (
                <div className="mt-5">
                  <DateRangeFilter
                    range={dateRange}
                    timeline={dateAxis.timeline}
                    ranges={dateAxis.ranges}
                    counts={options.date}
                    onRangeChange={setDateRange}
                  />
                </div>
              )}
              {activeFilterCount > 0 && (
                <div className="mt-4 flex justify-end">
                  <button
                    onClick={() => updateParams((params) => {
                      FILTER_PARAMS.forEach((k) => params.delete(k));
                    })}
                    className="press-morph h-9 px-4 rounded-full text-sm font-semibold text-primary hover:bg-primary/[0.08] transition-colors"
                  >
                    Clear all filters
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        <IndustryMatches key={`${urlSearch}|${industryFilter}`} query={urlSearch} division={industryFilter} />

        {/* Results count, view & sort */}
        {/* One line at every width: on phones the count drops to "50 of
            767" (screen readers still hear the whole sentence) and the gaps
            tighten, rather than the controls wrapping under it. If space
            still runs out, the sort select narrows; the count never does. */}
        <div className="flex items-center justify-between gap-3 sm:gap-4 mb-4">
          <p className="flex-shrink-0 whitespace-nowrap text-sm text-gray-500 tabular-nums">
            <span className="sr-only sm:not-sr-only">Showing </span>
            {visibleMergers.length} of {sortedMergers.length}
            <span className="sr-only sm:not-sr-only"> mergers</span>
          </p>
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <div role="group" aria-label="View" className="flex flex-shrink-0 gap-0.5">
              {[
                { value: 'cards', label: 'Cards', Icon: ViewAgendaIcon },
                { value: 'table', label: 'Table', Icon: TableIcon },
              ].map(({ value, label, Icon }) => {
                const active = value === listView;
                return (
                  <button
                    key={label}
                    type="button"
                    aria-pressed={active}
                    aria-label={`${label} view`}
                    title={`${label} view`}
                    onClick={() => {
                      setListView(value);
                      saveListView(value);
                    }}
                    // A connected button group: the outer ends round, the
                    // selected button a full pill.
                    className={`press-morph flex items-center gap-1.5 h-9 px-3 text-sm font-semibold ${
                      active
                        ? 'rounded-full bg-primary text-white'
                        : `${value === 'cards' ? 'rounded-l-full rounded-r-md' : 'rounded-r-full rounded-l-md'} bg-surface-container-high text-gray-700 hover:bg-surface-container-highest`
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="hidden sm:inline">{label}</span>
                  </button>
                );
              })}
            </div>
            <div className="flex min-w-0 items-center gap-2">
              <label htmlFor="sort" className="text-sm text-gray-500 hidden sm:inline">Sort by</label>
              <select
                id="sort"
                className="min-w-0 truncate h-9 px-4 bg-surface-container-high hover:bg-surface-container-highest rounded-full text-sm font-medium text-gray-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary transition-colors appearance-none cursor-pointer"
                value={sortField}
                onChange={(e) => {
                  const field = e.target.value;
                  // Keep the direction when only re-sorting the same field;
                  // switching fields starts from that field's natural direction.
                  setSort(field, field === sortField ? sortDir : SORT_FIELDS_BY_VALUE[field].defaultDir);
                }}
                aria-label="Sort field"
              >
                {SORT_FIELDS.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
              <button
                onClick={() => setSort(sortField, sortDir === 'asc' ? 'desc' : 'asc')}
                className="flex-shrink-0 inline-flex h-9 w-9 items-center justify-center rounded-full text-gray-600 hover:bg-gray-900/[0.08] transition-all"
                aria-label={`Change sort order to ${sortDir === 'asc' ? directionLabels.desc : directionLabels.asc}`}
                title={`${sortDir === 'asc' ? directionLabels.asc : directionLabels.desc} — click for ${sortDir === 'asc' ? directionLabels.desc : directionLabels.asc}`}
              >
                <ArrowDownwardIcon className={`h-4 w-4 transition-transform ${sortDir === 'asc' ? 'rotate-180' : ''}`} aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>

        {/* Mergers List */}
        <div ref={listRef}>
          {tableView ? (
            visibleMergers.length > 0 && (
              <MergerListTable
                mergers={visibleMergers}
                selectedIndex={selectedIndex}
                isTracked={isTracked}
                sortField={sortField}
                sortDir={sortDir}
                onSort={sortByColumn}
              />
            )
          ) : (
            // Two to a row once there's room, as the app lays out its
            // cards on a wide window.
            <div className="grid gap-3 lg:grid-cols-2">
              {visibleMergers.map((merger, idx) => (
                <MergerListCard
                  key={merger.merger_id}
                  merger={merger}
                  index={idx}
                  selected={idx === selectedIndex}
                  tracked={isTracked(merger.merger_id)}
                  onToggleTracking={toggleTracking}
                />
              ))}
            </div>
          )}
        </div>

        {hasMore && <div ref={sentinelRef} className="h-12" />}

        {sortedMergers.length === 0 && (
          <div className="text-center py-16">
            <div className="w-16 h-16 mx-auto mb-4 rounded-3xl bg-primary-container flex items-center justify-center">
              <SearchIcon className="w-8 h-8 text-gray-500" aria-hidden="true" />
            </div>
            <p className="text-gray-500 font-medium">
              {trackedOnly ? 'No tracked mergers yet' : 'No mergers found'}
            </p>
            <p className="text-gray-500 text-sm mt-1">Try adjusting your search or filters</p>
          </div>
        )}
      </div>
    </>
  );
}

export default Mergers;
