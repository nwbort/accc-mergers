import { useState } from 'react';
import { useNavigate } from 'react-router';
import { Bar, Line } from 'react-chartjs-2';
import '../utils/chartSetup';
import LoadingSpinner from '../components/LoadingSpinner';
import SegmentedToggle from '../components/SegmentedToggle';
import ErrorMessage from '../components/ErrorMessage';
import SEO from '../components/SEO';
import { useFetchData } from '../hooks/useFetchData';
import { formatDateMedium, formatMonthLabel, trailingMonths } from '../utils/dates';
import { industryPath } from '../utils/slug';
import { CHART_PALETTE as COLORS } from '../constants/chartColors';
import { CARD, SECTION_HEADING } from '../utils/classNames';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import { computeEcdf } from '../utils/durationEcdf';
import DurationEcdfChart from '../components/DurationEcdfChart';
import DecisionMakerChart from '../components/DecisionMakerChart';
import { PHASE_1_DEADLINE_BD, WAIVER_DEADLINE_BD } from '../constants/statutoryDeadlines';
import { analysisFetch } from '../utils/pageData';

// Title and description live in the shared table so this page and the
// build-time prerenderer emit the same <head>.
const PAGE_META = STATIC_PAGE_META['/analysis'];

const PENDING_WAIVERS_LABEL = 'Waivers under assessment (estimated)';
// The caseload chart's estimate, named to match its counted "Open waivers".
const OPEN_WAIVERS_ESTIMATED_LABEL = 'Open waivers (estimated)';

// The open-waiver band on the caseload chart, stronger than the shared light
// tint so it separates from the notifications fill beneath it.
const OPEN_WAIVERS_FILL = 'rgba(107, 143, 127, 0.4)';

// Internal label of the caseload chart's line-only waiver outline, which the
// legend and tooltip both leave out.
const CASELOAD_WAIVER_OUTLINE = 'Open waivers outline';

// Diagonal teal stripes for the estimated segment, so it reads as a
// projection on top of the counted waivers rather than as more of them.
// Built once; falls back to a flat tint where there is no 2D canvas (jsdom).
let stripePattern;
function pendingWaiversFill() {
  if (stripePattern !== undefined) return stripePattern;
  const size = 8;
  const tile = document.createElement('canvas');
  tile.width = size;
  tile.height = size;
  const ctx = tile.getContext?.('2d');
  if (!ctx) return COLORS.tealLight;
  ctx.fillStyle = COLORS.tealLight;
  ctx.fillRect(0, 0, size, size);
  ctx.strokeStyle = COLORS.teal;
  ctx.lineWidth = 2;
  // The main diagonal plus the two corner offcuts, so the stripes meet
  // seamlessly across tile edges.
  ctx.beginPath();
  ctx.moveTo(0, size);
  ctx.lineTo(size, 0);
  ctx.moveTo(-size / 2, size / 2);
  ctx.lineTo(size / 2, -size / 2);
  ctx.moveTo(size / 2, size * 1.5);
  ctx.lineTo(size * 1.5, size / 2);
  ctx.stroke();
  stripePattern = ctx.createPattern(tile, 'repeat') ?? COLORS.tealLight;
  return stripePattern;
}

// A movement with its sign, so a rise reads "+6" rather than "6".
function signed(n) {
  return `${n > 0 ? '+' : ''}${n}`;
}

function CaseloadStat({ label, value, note }) {
  return (
    <div>
      <p className={SECTION_HEADING}>{label}</p>
      <p className="text-2xl font-bold text-gray-900 mt-1.5 tracking-tight">{value}</p>
      {note && <p className="text-sm text-gray-500 mt-0.5">{note}</p>}
    </div>
  );
}

function CaseloadStatGroup({ title, swatch, className = '', children }) {
  return (
    <div role="group" aria-label={title} className={`w-full sm:w-auto ${className}`}>
      <p className="flex items-center gap-2 text-sm font-semibold text-gray-900 mb-2">
        <span aria-hidden="true" className="inline-block w-3 h-3 rounded-sm" style={{ backgroundColor: swatch }} />
        {title}
      </p>
      {/* Equal columns when stacked on a phone, so the two groups line up. */}
      <div className="grid grid-cols-2 gap-x-6 sm:flex sm:gap-x-10">{children}</div>
    </div>
  );
}

function Analysis() {
  const [analysisKey, analysisUrl] = analysisFetch();
  const { data, loading, error } = useFetchData(analysisUrl, { cacheKey: analysisKey });
  const navigate = useNavigate();
  const [calendarDays, setCalendarDays] = useState(false);

  if (loading) return <LoadingSpinner />;
  if (error) return <ErrorMessage error={error} />;
  if (!data) return null;

  const { phase1_duration, waiver_duration, industry_phase1_duration } = data;
  // Both monthly charts show this month and the twelve full months before it.
  // The volume series has no label for a month with nothing filed, so it is
  // anchored on the data's as-at month and its quiet months filled with zero.
  const asAtMonth = (data.open_caseload?.as_at ?? data.current_status?.as_at)?.slice(0, 7);
  const monthly_volume = trailingMonths(data.monthly_volume, { end: asAtMonth, fill: 0 });
  const phase1Stats = calendarDays ? phase1_duration.calendar_stats : phase1_duration.stats;
  const waiverStats = calendarDays ? waiver_duration.calendar_stats : waiver_duration.stats;

  const dayLabel = calendarDays ? 'calendar days' : 'business days';

  // --- Duration ECDFs ---
  // Both curves are drawn by the shared DurationEcdfChart, which /current-status
  // reuses over its rolling windows — the two pages have to stay comparable.
  const ecdfPoints = computeEcdf(phase1_duration.duration_histogram, calendarDays);
  const waiverEcdfPoints = computeEcdf(waiver_duration.duration_histogram, calendarDays);
  // The statutory clocks are counted in business days, so the reference line is
  // dropped rather than misplaced when the axis switches to calendar days.
  const phase1Deadline = calendarDays ? null : PHASE_1_DEADLINE_BD;
  const waiverDeadline = calendarDays ? null : WAIVER_DEADLINE_BD;

  // --- Monthly Volume ---
  // Guarded on presence, like the caseload: a deployed payload can predate it.
  const pendingWaivers = monthly_volume.waivers_pending_estimate;
  const hasPendingWaivers = Boolean(pendingWaivers?.some((n) => n > 0));
  const monthlyVolumeData = {
    labels: monthly_volume.labels.map(formatMonthLabel),
    datasets: [
      {
        label: 'Notifications',
        data: monthly_volume.notifications,
        backgroundColor: COLORS.primary,
        borderRadius: 4,
        maxBarThickness: 40,
      },
      {
        label: 'Waivers',
        data: monthly_volume.waivers,
        backgroundColor: COLORS.teal,
        borderRadius: 4,
        maxBarThickness: 40,
      },
      // Waivers only reach the register once decided, so the recent months
      // are topped up with the generator's estimate of those still being
      // assessed — drawn striped so it never reads as a count.
      ...(hasPendingWaivers ? [{
        label: PENDING_WAIVERS_LABEL,
        data: pendingWaivers,
        backgroundColor: pendingWaiversFill(),
        borderColor: COLORS.teal,
        borderWidth: 1.5,
        borderRadius: 4,
        maxBarThickness: 40,
      }] : []),
    ],
  };

  const monthlyVolumeOptions = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    plugins: {
      legend: {
        position: 'bottom',
        labels: {
          usePointStyle: true,
          pointStyle: 'rectRounded',
          padding: 16,
          font: { size: 12, family: 'Inter, sans-serif' },
        },
      },
      tooltip: {
        callbacks: {
          label: (ctx) => (ctx.dataset.label === PENDING_WAIVERS_LABEL
            ? `${ctx.dataset.label}: ~${ctx.parsed.y}`
            : `${ctx.dataset.label}: ${ctx.parsed.y}`),
        },
      },
    },
    scales: {
      x: {
        stacked: true,
        grid: { display: false },
        ticks: { font: { size: 11 } },
      },
      y: {
        stacked: true,
        beginAtZero: true,
        ticks: { stepSize: 5, font: { size: 11 } },
        grid: { color: 'rgba(0,0,0,0.04)' },
        title: {
          display: true,
          text: 'Count',
          font: { size: 12, family: 'Inter, sans-serif' },
          color: '#6b7280',
        },
      },
    },
  };

  // --- Open caseload (stock, not flow) ---
  // Guarded on presence: analysis.json is fetched from the deployed site, so a
  // build can be serving a payload generated before this series existed.
  const caseload = trailingMonths(data.open_caseload, { end: asAtMonth });
  const hasCaseload = Boolean(caseload?.labels?.length);

  let caseloadData = null;
  let caseloadOptions = null;
  let caseloadLatest = null;
  let caseloadDelta = null;
  let caseloadDeltaFrom = null;
  let caseloadAsAtLabel = null;
  let caseloadPartialLast = false;
  let hasCaseloadWaivers = false;
  let waiversOpenLatest = null;
  let waiversPendingLatest = 0;
  let waiversDelta = null;
  let waiversDeltaEstimated = false;

  if (hasCaseload) {
    const lastIndex = caseload.labels.length - 1;
    // The last point is measured at as_at rather than a month end, so it gets
    // a hollow marker: it's a reading mid-month, not a completed month.
    caseloadPartialLast = caseload.as_at?.slice(0, 7) === caseload.labels[lastIndex];
    caseloadLatest = caseload.notifications[lastIndex];
    caseloadAsAtLabel = caseload.as_at ? formatDateMedium(caseload.as_at) : null;

    // Six-month movement rather than a peak: the caseload has only ever
    // grown, so a peak stat would just restate the latest figure. Falls back
    // to the start of the series while less than six months of it exists.
    const compareIndex = Math.max(0, lastIndex - 6);
    const hasDelta = compareIndex !== lastIndex;
    if (hasDelta) {
      caseloadDelta = caseloadLatest - caseload.notifications[compareIndex];
      caseloadDeltaFrom = formatMonthLabel(caseload.labels[compareIndex]);
    }

    // Waivers stack on top of the notifications: those counted in hindsight
    // (decided since, so on the register), then the generator's estimate of
    // those still being assessed, which the register can't show yet. Guarded
    // on presence: a deployed payload can predate both series.
    const caseloadWaivers = caseload.waivers;
    const caseloadPending = caseload.waivers_pending_estimate
      ?? caseload.labels.map(() => 0);
    hasCaseloadWaivers = Array.isArray(caseloadWaivers) && caseloadWaivers.length === caseload.labels.length;
    const hasCaseloadPending = hasCaseloadWaivers && caseloadPending.some((n) => n > 0);
    if (hasCaseloadWaivers) {
      waiversPendingLatest = caseloadPending[lastIndex] ?? 0;
      waiversOpenLatest = caseloadWaivers[lastIndex] + waiversPendingLatest;
      // Same six-month movement as the notifications, over counted plus
      // estimated waivers, and approximate if either end leans on the estimate.
      if (hasDelta) {
        const comparePending = caseloadPending[compareIndex] ?? 0;
        waiversDelta = waiversOpenLatest - (caseloadWaivers[compareIndex] + comparePending);
        waiversDeltaEstimated = waiversPendingLatest > 0 || comparePending > 0;
      }
    }

    // Monotone rather than a free tension: a stacked band drawn with
    // overshooting curves can dip below the series it sits on.
    const waiverPoint = { pointRadius: 0, cubicInterpolationMode: 'monotone', borderWidth: 1.5 };

    // Where a month end carries an estimate, the counted and estimated waivers
    // read as one region: the counted band loses its top line there, and the
    // outline (and hover marker) moves to the top of the estimate. Where both
    // ends of a segment are fully counted, the estimate draws nothing at all —
    // not even its zero-height fill, which the curve interpolation would
    // otherwise open into a sliver between two different curves.
    const isEstimated = (i) => (caseloadPending[i] ?? 0) > 0;
    const segmentEstimated = (ctx) => isEstimated(ctx.p0DataIndex) || isEstimated(ctx.p1DataIndex);

    caseloadData = {
      labels: caseload.labels.map(formatMonthLabel),
      datasets: [
        {
          label: 'Open notifications',
          data: caseload.notifications,
          borderColor: COLORS.primary,
          backgroundColor: COLORS.primaryLight,
          fill: 'origin',
          cubicInterpolationMode: 'monotone',
          borderWidth: 2,
          pointRadius: caseload.notifications.map((_, i) =>
            i === lastIndex && caseloadPartialLast ? 5 : 3),
          pointBackgroundColor: caseload.notifications.map((_, i) =>
            i === lastIndex && caseloadPartialLast ? '#ffffff' : COLORS.primary),
          pointBorderColor: COLORS.primary,
          pointBorderWidth: 2,
          pointHoverRadius: 6,
        },
        ...(hasCaseloadWaivers ? [{
          label: 'Open waivers',
          data: caseloadWaivers,
          borderColor: COLORS.teal,
          backgroundColor: OPEN_WAIVERS_FILL,
          pointBackgroundColor: COLORS.teal,
          fill: '-1',
          ...waiverPoint,
          pointHoverRadius: caseloadWaivers.map((_, i) => (isEstimated(i) ? 0 : 4)),
          // Outlined by its own line-only twin below instead: styling this
          // band's segments would split its fill too, leaving a seam.
          ...(hasCaseloadPending ? { borderWidth: 0 } : {}),
        }] : []),
        ...(hasCaseloadPending ? [{
          label: OPEN_WAIVERS_ESTIMATED_LABEL,
          data: caseloadPending,
          borderColor: COLORS.teal,
          borderDash: [4, 3],
          backgroundColor: pendingWaiversFill(),
          pointBackgroundColor: COLORS.teal,
          fill: '-1',
          ...waiverPoint,
          pointHoverRadius: caseloadPending.map((_, i) => (isEstimated(i) ? 4 : 0)),
          segment: {
            borderColor: (ctx) => (segmentEstimated(ctx) ? undefined : 'transparent'),
            backgroundColor: (ctx) => (segmentEstimated(ctx) ? undefined : 'transparent'),
          },
        }, {
          // The counted band's top line, drawn only where it is the top of
          // the waivers. Unfilled, so its segment styling splits nothing.
          // A stack of its own, so it carries its running total itself.
          label: CASELOAD_WAIVER_OUTLINE,
          data: caseloadWaivers.map((n, i) => n + caseload.notifications[i]),
          stack: 'outline',
          borderColor: COLORS.teal,
          fill: false,
          ...waiverPoint,
          pointHoverRadius: 0,
          segment: {
            borderColor: (ctx) => (segmentEstimated(ctx) ? 'transparent' : undefined),
          },
        }] : []),
      ],
    };

    caseloadOptions = {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      // Snap to the nearest month anywhere over the plot, rather than only
      // with the pointer on a point.
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          display: hasCaseloadWaivers,
          position: 'bottom',
          // Plain boxes, not point styles, so each swatch is the band's own
          // fill and the estimate's stripes show in the key.
          labels: {
            filter: (item) => item.text !== CASELOAD_WAIVER_OUTLINE,
            boxWidth: 14,
            boxHeight: 14,
            padding: 16,
            font: { size: 12, family: 'Inter, sans-serif' },
          },
        },
        tooltip: {
          // The chart keeps counted and estimated waivers visually apart, but
          // the tooltip gives one waiver figure: the estimate line is folded
          // into the counted one, and a month with no waivers open says
          // nothing about them.
          filter: (item) => {
            if (item.dataset.label === OPEN_WAIVERS_ESTIMATED_LABEL) return false;
            if (item.dataset.label === CASELOAD_WAIVER_OUTLINE) return false;
            if (item.dataset.label === 'Open waivers') {
              return item.raw + (caseloadPending[item.dataIndex] ?? 0) > 0;
            }
            return true;
          },
          callbacks: {
            title: (items) => {
              const i = items[0].dataIndex;
              return i === lastIndex && caseloadPartialLast
                ? `As at ${caseloadAsAtLabel}`
                : `End of ${items[0].label}`;
            },
            // The stacked y is a running total, so read the dataset's own
            // value rather than parsed.y.
            label: (item) => {
              if (item.dataset.label === 'Open waivers') {
                const estimated = isEstimated(item.dataIndex);
                const total = item.raw + (caseloadPending[item.dataIndex] ?? 0);
                return estimated
                  ? `~${total} waiver${total === 1 ? '' : 's'} still open (estimated)`
                  : `${total} waiver${total === 1 ? '' : 's'} still open`;
              }
              const count = item.raw;
              return `${count} notification${count === 1 ? '' : 's'} still open`;
            },
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { size: 11 } },
        },
        y: {
          stacked: true,
          beginAtZero: true,
          ticks: { precision: 0, font: { size: 11 } },
          grid: { color: 'rgba(0,0,0,0.04)' },
          title: {
            display: true,
            text: hasCaseloadWaivers ? 'Open matters' : 'Open notifications',
            font: { size: 12, family: 'Inter, sans-serif' },
            color: '#6b7280',
          },
        },
      },
    };
  }

  // --- Industry Phase 1 Duration Comparison ---
  const industryDurationField = calendarDays ? 'average_calendar_days' : 'average_business_days';
  const industryDurations = industry_phase1_duration || [];

  // "Overall" reference bar, covering every industry, slotted in by value
  // alongside the rest rather than pinned to an end.
  const overallEntry = phase1_duration.stats.average != null ? {
    code: null,
    name: 'Overall',
    average_business_days: phase1_duration.stats.average,
    median_business_days: phase1_duration.stats.median,
    average_calendar_days: phase1_duration.calendar_stats.average,
    median_calendar_days: phase1_duration.calendar_stats.median,
    count: phase1_duration.stats.count,
  } : null;

  // Chart.js renders index 0 at the top of a horizontal bar chart, so sort
  // descending by the currently displayed metric to put the longest
  // durations at the top.
  const industryChartRows = (overallEntry ? [...industryDurations, overallEntry] : industryDurations)
    .slice()
    .sort((a, b) => b[industryDurationField] - a[industryDurationField]);

  const industryDurationData = {
    labels: industryChartRows.map(d => d.name),
    datasets: [
      {
        label: `Avg phase 1 duration (${dayLabel})`,
        data: industryChartRows.map(d => d[industryDurationField]),
        backgroundColor: industryChartRows.map(d => d.code === null ? COLORS.accent : COLORS.primary),
        borderRadius: 4,
        maxBarThickness: 22,
      },
    ],
  };

  const handleIndustryChartClick = (event, elements) => {
    if (elements.length > 0) {
      const { index } = elements[0];
      const industry = industryChartRows[index];
      if (industry && industry.code !== null) {
        navigate(industryPath(industry.code, industry.name));
      }
    }
  };

  const industryDurationOptions = {
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    onClick: handleIndustryChartClick,
    onHover: (event, elements) => {
      event.native.target.style.cursor = elements.length > 0 ? 'pointer' : 'default';
    },
    plugins: {
      legend: { display: false },
      tooltip: {
        callbacks: {
          label: (item) => {
            const d = industryChartRows[item.dataIndex];
            return [
              `Avg: ${d.average_business_days} business days (${d.average_calendar_days} calendar)`,
              `Median: ${d.median_business_days} business days (${d.median_calendar_days} calendar)`,
              `${d.count} completed review${d.count === 1 ? '' : 's'}`,
            ];
          },
        },
      },
    },
    scales: {
      x: {
        beginAtZero: true,
        title: {
          display: true,
          text: calendarDays ? 'Average calendar days' : 'Average business days',
          font: { size: 12, family: 'Inter, sans-serif' },
          color: '#6b7280',
        },
        grid: { color: 'rgba(0,0,0,0.04)' },
        ticks: { font: { size: 11 } },
      },
      y: {
        grid: { display: false },
        ticks: { font: { size: 11 } },
      },
    },
  };

  return (
    <>
      <SEO
        title={PAGE_META.title}
        description={PAGE_META.description}
        url="/analysis"
        image={PAGE_META.image}
        imageAlt={PAGE_META.imageAlt}
      />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        {/* The page leads straight into content, so the document's h1 is
            visually hidden rather than dropped: it names the page for screen
            readers and keeps the heading outline starting at level 1. */}
        <h1 className="sr-only">Analysis</h1>

        {/* Summary Stat Cards */}
        <div className="mb-8">
          <div className="flex justify-end mb-3">
            <SegmentedToggle
              ariaLabel="Day count"
              options={[
                { value: false, label: 'Business days' },
                { value: true, label: 'Calendar days' },
              ]}
              value={calendarDays}
              onChange={setCalendarDays}
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {/* Notifications phase 1 */}
            <div className={`${CARD} overflow-hidden`}>
              <div className="px-5 py-3 bg-primary">
                <p className="text-sm font-semibold text-white">Notifications phase 1</p>
              </div>
              <div className="grid grid-cols-2 divide-x divide-gray-100">
                <div className="p-5">
                  <p className={SECTION_HEADING}>Avg duration</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1.5 tracking-tight">
                    {phase1Stats.average ? `${phase1Stats.average} days` : 'N/A'}
                  </p>
                  {phase1Stats.count && (
                    <p className="text-sm text-gray-500 mt-0.5">{phase1Stats.count} completed</p>
                  )}
                </div>
                <div className="p-5">
                  <p className={SECTION_HEADING}>Median duration</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1.5 tracking-tight">
                    {phase1Stats.median ? `${phase1Stats.median} days` : 'N/A'}
                  </p>
                  {phase1Stats.min && phase1Stats.max && (
                    <p className="text-sm text-gray-500 mt-0.5">Range {phase1Stats.min}–{phase1Stats.max} days</p>
                  )}
                </div>
              </div>
            </div>

            {/* Waivers */}
            <div className={`${CARD} overflow-hidden`}>
              <div className="px-5 py-3 bg-primary">
                <p className="text-sm font-semibold text-white">Waivers</p>
              </div>
              <div className="grid grid-cols-2 divide-x divide-gray-100">
                <div className="p-5">
                  <p className={SECTION_HEADING}>Avg duration</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1.5 tracking-tight">
                    {waiverStats.average ? `${waiverStats.average} days` : 'N/A'}
                  </p>
                  {waiverStats.count && (
                    <p className="text-sm text-gray-500 mt-0.5">{waiverStats.count} completed</p>
                  )}
                </div>
                <div className="p-5">
                  <p className={SECTION_HEADING}>Median duration</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1.5 tracking-tight">
                    {waiverStats.median ? `${waiverStats.median} days` : 'N/A'}
                  </p>
                  {waiverStats.min && waiverStats.max && (
                    <p className="text-sm text-gray-500 mt-0.5">Range {waiverStats.min}–{waiverStats.max} days</p>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Monthly Volume */}
        <div className="grid grid-cols-1 gap-6 mb-8">
          <div className={`${CARD} overflow-hidden`}>
            <div className="px-6 py-5 border-b border-gray-100">
              <h2 id="chart-monthly-volume-title" className="text-base font-semibold text-gray-900">Monthly notification volume</h2>
              <p className="text-sm text-gray-500 mt-0.5">
                Number of merger notifications and waiver applications per month
              </p>
            </div>
            <div className="p-6">
              <div
                className="h-72"
                role="img"
                aria-labelledby="chart-monthly-volume-title"
                aria-describedby="chart-monthly-volume-summary"
              >
                <Bar data={monthlyVolumeData} options={monthlyVolumeOptions} role="presentation" />
              </div>
              <div className="sr-only">
                <table id="chart-monthly-volume-summary">
                  <caption>Merger notifications and waiver applications per month</caption>
                  <thead>
                    <tr>
                      <th>Month</th><th>Notifications</th><th>Waivers</th>
                      {hasPendingWaivers && <th>{PENDING_WAIVERS_LABEL}</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {monthly_volume.labels.map((month, i) => (
                      <tr key={month}>
                        <td>{formatMonthLabel(month)}</td>
                        <td>{monthly_volume.notifications[i]}</td>
                        <td>{monthly_volume.waivers[i]}</td>
                        {hasPendingWaivers && <td>{pendingWaivers[i] ? `~${pendingWaivers[i]}` : 0}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-xs text-gray-500 mt-3">
                Waivers are recorded on the ACCC's register when they are decided. This means the number of waiver applications in a month can rise for up to 25 business days after the month ends.
              </p>
            </div>
          </div>
        </div>

        {/* Open caseload */}
        {hasCaseload && (
          <section className="mb-8">
            <div className={`${CARD} overflow-hidden`}>
              <div className="px-6 py-5 border-b border-gray-100">
                <h2 id="chart-caseload-title" className="text-base font-semibold text-gray-900">
                  {hasCaseloadWaivers ? 'Open caseload' : <>Open caseload &ndash; notifications</>}
                </h2>
                <p className="text-sm text-gray-500 mt-0.5">
                  {hasCaseloadWaivers
                    ? 'Notifications and waiver applications still before the ACCC at each month end'
                    : 'Notifications still before the ACCC at each month end'}
                </p>
              </div>
              <div className="p-6">
                {hasCaseloadWaivers ? (
                  // Two labelled groups, each keyed to its band's colour, so
                  // it's plain which pair of figures is about which matters.
                  <div className="flex flex-wrap gap-y-5 mb-5">
                    <CaseloadStatGroup
                      title="Notifications"
                      swatch={COLORS.primary}
                      className="sm:pr-10"
                    >
                      <CaseloadStat label="Open now" value={caseloadLatest} note={caseloadAsAtLabel && `as at ${caseloadAsAtLabel}`} />
                      {caseloadDelta !== null && (
                        <CaseloadStat label="Change" value={signed(caseloadDelta)} note={`since ${caseloadDeltaFrom}`} />
                      )}
                    </CaseloadStatGroup>
                    <CaseloadStatGroup
                      title="Waivers"
                      swatch={COLORS.teal}
                      className="sm:pl-10 sm:border-l sm:border-gray-200"
                    >
                      <CaseloadStat
                        label="Open now"
                        value={`${waiversPendingLatest > 0 ? '~' : ''}${waiversOpenLatest}`}
                        note={waiversPendingLatest > 0 ? 'estimated' : caseloadAsAtLabel && `as at ${caseloadAsAtLabel}`}
                      />
                      {waiversDelta !== null && (
                        <CaseloadStat
                          label="Change"
                          value={`${waiversDeltaEstimated ? '~' : ''}${signed(waiversDelta)}`}
                          note={`since ${caseloadDeltaFrom}`}
                        />
                      )}
                    </CaseloadStatGroup>
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-x-10 gap-y-3 mb-5">
                    <CaseloadStat label="Open now" value={caseloadLatest} note={caseloadAsAtLabel && `as at ${caseloadAsAtLabel}`} />
                    {caseloadDelta !== null && (
                      <CaseloadStat label="Change" value={signed(caseloadDelta)} note={`since ${caseloadDeltaFrom}`} />
                    )}
                  </div>
                )}
                <div
                  className="h-72"
                  role="img"
                  aria-labelledby="chart-caseload-title"
                  aria-describedby="chart-caseload-summary"
                >
                  <Line data={caseloadData} options={caseloadOptions} role="presentation" />
                </div>
                <div className="sr-only">
                  <table id="chart-caseload-summary">
                    <caption>
                      {hasCaseloadWaivers
                        ? 'Open notifications and waiver applications at each month end'
                        : 'Open notifications at each month end'}
                    </caption>
                    <thead>
                      <tr>
                        <th>Month</th>
                        <th>Open notifications</th>
                        {hasCaseloadWaivers && <th>Open waivers</th>}
                        {hasCaseloadWaivers && <th>{OPEN_WAIVERS_ESTIMATED_LABEL}</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {caseload.labels.map((month, i) => (
                        <tr key={month}>
                          <td>{formatMonthLabel(month)}</td>
                          <td>{caseload.notifications[i]}</td>
                          {hasCaseloadWaivers && <td>{caseload.waivers[i]}</td>}
                          {hasCaseloadWaivers && (
                            <td>{caseload.waivers_pending_estimate?.[i] ? `~${caseload.waivers_pending_estimate[i]}` : 0}</td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Industry Phase 1 Duration Comparison */}
        {industryDurations.length > 0 && (
          <section className="mb-8">
            <div className={`${CARD} overflow-hidden`}>
              <div className="px-6 py-5 border-b border-gray-100">
                <h2 id="chart-industry-duration-title" className="text-base font-semibold text-gray-900">Phase 1 duration by industry</h2>
                <p className="text-sm text-gray-500 mt-0.5">
                  Average phase 1 duration for completed reviews, by top-level industry. Click a bar to view that industry.
                </p>
              </div>
              <div className="p-6">
                <div
                  style={{ height: `${Math.max(320, industryChartRows.length * 32)}px` }}
                  role="img"
                  aria-labelledby="chart-industry-duration-title"
                  aria-describedby="chart-industry-duration-summary"
                >
                  <Bar data={industryDurationData} options={industryDurationOptions} role="presentation" />
                </div>
                <div className="sr-only">
                  <table id="chart-industry-duration-summary">
                    <caption>Average phase 1 duration by industry, in {dayLabel}</caption>
                    <thead><tr><th>Industry</th><th>Average duration ({dayLabel})</th><th>Completed reviews</th></tr></thead>
                    <tbody>
                      {industryChartRows.map((row) => (
                        <tr key={row.name}>
                          <td>{row.name}</td>
                          <td>{row[industryDurationField]}</td>
                          <td>{row.count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </section>
        )}

        <DecisionMakerChart
          id="chart-decision-makers"
          title="Who decides mergers"
          rows={data.by_commission_division}
          medianLabel="Median phase 1"
        />

        <DecisionMakerChart
          id="chart-waiver-decision-makers"
          title="Who decides waivers"
          rows={data.waiver_by_commission_division}
          medianLabel="Median"
        />

        {/* Phase 1 Duration ECDF */}
        {ecdfPoints.length > 0 && (
          <section className="mb-8">
            <div className={`${CARD} overflow-hidden`}>
              <div className="px-6 py-5 border-b border-gray-100">
                <h2 id="chart-phase1-ecdf-title" className="text-base font-semibold text-gray-900">
                  Phase 1 duration: share of reviews concluded
                </h2>
                <p className="text-sm text-gray-500 mt-0.5">
                  Proportion of phase 1 reviews completed by the given number of {dayLabel}.
                </p>
              </div>
              <div className="p-6">
                <DurationEcdfChart
                  points={ecdfPoints}
                  median={phase1Stats.median}
                  deadline={phase1Deadline}
                  dayLabel={dayLabel}
                  seriesLabel="% of reviews concluded"
                  color={COLORS.primary}
                  titleId="chart-phase1-ecdf-title"
                  summaryId="chart-phase1-ecdf-summary"
                  caption={`Cumulative share of completed phase 1 reviews concluded by ${dayLabel}`}
                  countHeading="Reviews concluded"
                  minAxisMax={PHASE_1_DEADLINE_BD}
                />
              </div>
            </div>
          </section>
        )}

        {/* Waiver Duration ECDF */}
        {waiverEcdfPoints.length > 0 && (
          <section className="mb-8">
            <div className={`${CARD} overflow-hidden`}>
              <div className="px-6 py-5 border-b border-gray-100">
                <h2 id="chart-waiver-ecdf-title" className="text-base font-semibold text-gray-900">
                  Waiver duration: share of applications concluded
                </h2>
                <p className="text-sm text-gray-500 mt-0.5">
                  Proportion of waiver applications decided by the given number of {dayLabel}.
                </p>
              </div>
              <div className="p-6">
                <DurationEcdfChart
                  points={waiverEcdfPoints}
                  median={waiverStats.median}
                  deadline={waiverDeadline}
                  dayLabel={dayLabel}
                  seriesLabel="% of waivers concluded"
                  color={COLORS.teal}
                  titleId="chart-waiver-ecdf-title"
                  summaryId="chart-waiver-ecdf-summary"
                  caption={`Cumulative share of waiver applications decided by ${dayLabel}`}
                  countHeading="Waivers decided"
                  minAxisMax={WAIVER_DEADLINE_BD}
                />
              </div>
            </div>
          </section>
        )}

      </div>
    </>
  );
}

export default Analysis;
