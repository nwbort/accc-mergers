import { Link } from 'react-router';
import { mergerPath } from '../utils/slug';
import { MdChatBubble } from 'react-icons/md';
import ReactMarkdown from 'react-markdown';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import StatusBadge from '../components/StatusBadge';
import WaiverBadge from '../components/WaiverBadge';
import AppealBadge from '../components/AppealBadge';
import JudicialReviewBadge from '../components/JudicialReviewBadge';
import ExternalLinkIcon from '../components/ExternalLinkIcon';
import SectionIcon from '../components/SectionIcon';
import SEO from '../components/SEO';
import { formatDate } from '../utils/dates';
import { useFetchData } from '../hooks/useFetchData';
import { getOutcomeRail } from '../constants/outcomeRail';
import { PROSE_MARKDOWN, CARD } from '../utils/classNames';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import { commentaryFetch } from '../utils/pageData';
import { useFadeIn } from '../hooks/useFadeIn';

// Title and description live in the shared table so this page and the
// build-time prerenderer emit the same <head>.
const PAGE_META = STATIC_PAGE_META['/commentary'];

function Commentary() {
  const [commentaryKey, commentaryUrl] = commentaryFetch();
  const { data, loading, error } = useFetchData(commentaryUrl, { cacheKey: commentaryKey });
  const items = data?.items || [];

  if (loading) return <LoadingSpinner />;
  if (error) return <ErrorMessage error={error} />;

  return (
    <>
      <SEO
        title={PAGE_META.title}
        description={PAGE_META.description}
        url="/commentary"
      />
      <CommentaryList items={items} />
    </>
  );
}

/**
 * The page body, given commentary.json's items. Split from the fetching page
 * so the build-time prerenderer (src/prerender/renderStatic.jsx) can render
 * exactly this markup from the data file.
 */
export function CommentaryList({ items }) {
  // No fade over its own prerendered HTML on first load (useFadeIn).
  const fadeIn = useFadeIn();
  return (
    <>
      <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8${fadeIn}`}>
        <header className="mb-6 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
          <div>
            <h1 className="text-3xl sm:text-4xl type-emphasized text-gray-900">
              Commentary
            </h1>
            <p className="mt-1 text-sm text-gray-500 max-w-xl">
              Notes on the matters worth a closer look: firsts under the new
              regime, appeals, and what the ACCC's decisions say.
            </p>
          </div>
          <div className="shrink-0">
            <div className="text-2xl font-bold tracking-tight text-gray-900 tabular-nums">{items.length}</div>
            <div className="text-xs text-gray-500">{items.length === 1 ? 'entry' : 'entries'}</div>
          </div>
        </header>

        {/* Commentary List */}
        <div className="space-y-4">
          {items.map((item) => {
            // Mirrors the merger list card (Mergers.jsx): a solid outcome
            // badge leading the title, with a colour-matched rail down the
            // left edge, rather than the tinted status chip this page used
            // to show in the top-right corner.
            const railColor = getOutcomeRail({
              status: item.status,
              determination: item.accc_determination,
              appeal: item.appeal,
            });
            return (
              <div
                key={item.merger_id}
                className={`relative overflow-hidden ${CARD}`}
              >
                <span
                  className={`absolute inset-y-0 left-0 w-1.5 ${railColor}`}
                  aria-hidden="true"
                />
                {/* Header */}
                <div className="p-5 pl-6">
                  <div className="flex flex-wrap items-center gap-1.5 mb-2">
                    <StatusBadge
                      status={item.status}
                      determination={item.accc_determination}
                      appeal={item.appeal}
                      solid
                    />
                    {item.under_appeal && <AppealBadge solid />}
                    {item.under_judicial_review && <JudicialReviewBadge solid />}
                    {item.is_waiver && <WaiverBadge solid />}
                  </div>
                  <Link
                    to={mergerPath(item.merger_id, item.merger_name)}
                    className="block text-base font-semibold text-gray-900 hover:text-primary transition-colors"
                  >
                    {item.merger_name}
                  </Link>
                  <p className="text-xs text-gray-500 mt-1">
                    {item.merger_id} · {item.stage || 'N/A'} · {item.is_waiver ? 'Applied' : 'Notified'}: {formatDate(item.effective_notification_datetime)}
                    {item.determination_publication_date && (
                      <>
                        {' · '}
                        {item.determination_url ? (
                          <a
                            href={item.determination_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-primary underline underline-offset-2 decoration-primary/40 hover:decoration-primary hover:text-primary-dark transition-colors"
                            aria-label="View determination document"
                          >
                            Determined: {formatDate(item.determination_publication_date)}
                            <ExternalLinkIcon className="h-3 w-3" />
                          </a>
                        ) : (
                          `Determined: ${formatDate(item.determination_publication_date)}`
                        )}
                      </>
                    )}
                  </p>
                </div>

                {/* Comments: the site's own voice, in the same primary
                    container the merger page's Commentary card wears */}
                {item.comments && item.comments.length > 0 && (
                  <div className="bg-[color-mix(in_srgb,#aff0d5_50%,white)] divide-y divide-primary/10">
                    {item.comments.map((comment, commentIdx) => (
                      <div key={commentIdx} className="p-5 pl-6">
                        <div className="flex items-start gap-4">
                          <SectionIcon shape="cookie9" icon={MdChatBubble} tone="deep" />
                          <div className="flex-1 min-w-0 pt-1">
                            {comment.commentary && (
                              <div className={PROSE_MARKDOWN} role="article" aria-label={`Commentary on ${item.merger_name}`}>
                                <ReactMarkdown>{comment.commentary}</ReactMarkdown>
                              </div>
                            )}
                            {comment.tags && comment.tags.length > 0 && (
                              <div className="flex flex-wrap gap-1.5 mt-3">
                                {comment.tags.map((tag, tagIdx) => (
                                  <span
                                    key={`tag-${tag}-${tagIdx}`}
                                    className="inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold leading-none bg-white/80 text-on-primary-container"
                                  >
                                    {tag}
                                  </span>
                                ))}
                              </div>
                            )}
                            <div className="flex items-center gap-3 mt-3">
                              {comment.date && (
                                <p className="text-xs text-gray-600">
                                  Updated {formatDate(comment.date)}
                                </p>
                              )}
                              {comment.author && (
                                <p className="text-xs text-gray-600">
                                  by {comment.author}
                                </p>
                              )}
                            </div>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {items.length === 0 && (
          <div className="text-center py-16">
            <p className="text-gray-500 font-medium">No commentary available yet</p>
          </div>
        )}
      </div>
    </>
  );
}

export default Commentary;
