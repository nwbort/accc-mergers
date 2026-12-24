import { Navigate } from 'react-router';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorCard from '../components/ErrorCard';
import IndustryMergerGroups from '../components/IndustryMergerGroups';
import PhaseDurationComparison from '../components/PhaseDurationComparison';
import SEO from '../components/SEO';
import Breadcrumb from '../components/Breadcrumb';
import DetailStatGrid from '../components/DetailStatGrid';
import PartyMembers from '../components/PartyMembers';
import { API_ENDPOINTS } from '../config';
import { useFetchData } from '../hooks/useFetchData';
import { useDecodedParam } from '../hooks/useDecodedParam';
import { partyMeta } from '../utils/pageMeta';
import { CARD, SECTION_HEADING } from '../utils/classNames';
import { DASHBOARD_STATS_KEY, partyShardFetch } from '../utils/pageData';

const ROLE_LABELS = {
  acquirer: 'As acquirer',
  target: 'As target',
  other: 'As other party',
};

function PartyDetail() {
  const decodedId = useDecodedParam('id');

  // Party records are packed into fixed shard buckets, so this fetches the
  // bucket the id hashes into and picks the record out of it. The bucket is
  // computed from the id alone (no index lookup), so a party page is still one
  // request. Caching on the bucket rather than the party is a small bonus:
  // browsing several parties often reuses an already-fetched bucket.
  const [shardKey, shardUrl] = decodedId ? partyShardFetch(decodedId) : [undefined, null];
  const { data: shard, loading, error } = useFetchData(shardUrl, { cacheKey: shardKey });

  const data = shard?.parties?.[decodedId] ?? null;

  // Overall all-mergers figures, for comparing this party's Phase 1 duration
  // against the market as a whole. Non-fatal if it fails to load.
  const { data: statsData } = useFetchData(
    data ? API_ENDPOINTS.stats : null,
    data ? { cacheKey: DASHBOARD_STATS_KEY } : {}
  );

  // Two ways a party can be missing: its bucket doesn't exist (nothing hashes
  // there), or the bucket loaded fine but holds no such id. Usually its page
  // went when it was grouped with related parties, so the reader goes to the
  // list, where the group can be found.
  const isNotFound = error === 'HTTP 404' || (!loading && !error && !!shard && !data);

  if (loading) return <LoadingSpinner />;

  if (isNotFound) return <Navigate to="/parties" replace />;

  if (error) {
    return (
      <ErrorCard
        title="Error loading party"
        message={error}
        backTo="/parties"
        backLabel="Back to parties"
      />
    );
  }

  if (!data) return null;

  // Built by the same helper the build-time prerenderer uses, so the raw HTML
  // crawlers read and the head React renders here cannot drift apart.
  const meta = partyMeta(data, decodedId);
  const partyName = meta.name;
  const mergerCount = meta.mergerCount;
  const members = data.members || [];
  const mergersByRole = data.mergers || {};

  const statCards = [
    { label: 'Total reviews', value: mergerCount },
    { label: 'Phase 2 reviews', value: data.phase_2_count ?? 0 },
    { label: 'Waivers', value: data.waiver_count ?? 0 },
    { label: 'Under assessment', value: data.active_count ?? 0 },
  ];

  const duration = data.phase_duration;
  const comparisons = [];
  if (statsData?.phase_duration) {
    comparisons.push({ name: 'All mergers', duration: statsData.phase_duration });
  }

  const waiverDuration = data.waiver_duration;
  const waiverComparisons = [];
  if (statsData?.waiver_duration?.average_business_days != null) {
    waiverComparisons.push({ name: 'All mergers', duration: statsData.waiver_duration });
  }

  const roles = ['acquirer', 'target', 'other'].filter((role) => (mergersByRole[role] || []).length > 0);

  return (
    <>
      <SEO
        title={meta.title}
        description={meta.description}
        url={meta.path}
        structuredData={meta.structuredData}
      />
      <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        <Breadcrumb
          ariaLabel="Party breadcrumb"
          items={[
            { label: 'Parties', to: '/parties' },
            { label: partyName },
          ]}
        />

        <div className={`${CARD} p-6 mb-6 card-accent`}>
          <h1 className="text-2xl sm:text-3xl type-emphasized text-gray-900">{partyName}</h1>
          <p className="text-sm text-gray-500 mt-1">
            {mergerCount} merger{mergerCount !== 1 ? 's' : ''}
          </p>
          {/* Same text and classes as prerender.js's partyBody (DETAIL_DESCRIPTION
              and DETAIL_SUMMARY). The description is hand-written, so most
              parties have none. */}
          {meta.about && (
            <p className="text-base text-gray-800 mt-4 leading-relaxed">{meta.about}</p>
          )}
          {meta.summary && (
            <p className="text-sm text-gray-600 mt-3 leading-relaxed">{meta.summary}</p>
          )}

          <PartyMembers members={members} partyName={partyName} />
        </div>

        {mergerCount > 0 && <DetailStatGrid statCards={statCards} />}

        {mergerCount > 0 && duration?.average_business_days != null && (
          <div className="mb-6">
            <PhaseDurationComparison
              duration={duration}
              comparisons={comparisons}
              subjectLabel="This party"
            />
          </div>
        )}

        {mergerCount > 0 && waiverDuration?.average_business_days != null && (
          <div className="mb-6">
            <PhaseDurationComparison
              title="Waiver duration"
              duration={waiverDuration}
              comparisons={waiverComparisons}
              subjectLabel="This party"
            />
          </div>
        )}

        {roles.map((role) => (
          <div key={role} className="mb-8">
            <h2 className={`${SECTION_HEADING} mb-3`}>
              {ROLE_LABELS[role]}
            </h2>
            <IndustryMergerGroups mergers={mergersByRole[role]} />
          </div>
        ))}

        {mergerCount === 0 && (
          <div className="text-center py-16">
            <p className="text-gray-500 font-medium">No mergers found for this party</p>
          </div>
        )}
      </div>
    </>
  );
}

export default PartyDetail;
