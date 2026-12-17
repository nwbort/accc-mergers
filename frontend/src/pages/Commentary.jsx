import { Link } from 'react-router';
import { mergerPath } from '../utils/slug';
import { ChatBubbleIcon } from '../icons';
import ReactMarkdown from 'react-markdown';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import MergerCardFace from '../components/MergerCardFace';
import ExternalLinkIcon from '../components/ExternalLinkIcon';
import SectionIcon from '../components/SectionIcon';
import SEO from '../components/SEO';
import { formatDateMedium } from '../utils/dates';
import { useFetchData } from '../hooks/useFetchData';
import { getOutcomeCardTint } from '../constants/outcomeCard';
import { PROSE_MARKDOWN } from '../utils/classNames';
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
        <header className="mb-6 flex items-end justify-between gap-4">
          <h1 className="text-3xl sm:text-4xl type-emphasized text-gray-900">
            Commentary
          </h1>
          <div className="shrink-0 text-right">
            <div className="text-2xl font-bold tracking-tight text-gray-900 tabular-nums">{items.length}</div>
            <div className="text-xs text-gray-500">{items.length === 1 ? 'entry' : 'entries'}</div>
          </div>
        </header>

        <div className="space-y-4">
          {items.map((item) => <CommentaryCard key={item.merger_id} item={item} />)}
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

/**
 * One matter and what has been said about it: the merger list's card
 * (MergerCardFace, tinted with the outcome's colour) with the commentary on a
 * white panel inside it, each note led by the chat icon the merger page's
 * Commentary card wears.
 */
function CommentaryCard({ item }) {
  const statusInput = {
    status: item.status,
    determination: item.accc_determination,
    hasConditions: item.has_conditions,
    appeal: item.appeal,
  };
  const meta = [
    <span key="id">{item.merger_id}</span>,
    item.stage && <span key="stage">{item.stage}</span>,
    item.effective_notification_datetime && (
      <span key="filed">
        {item.is_waiver ? 'Applied' : 'Notified'} {formatDateMedium(item.effective_notification_datetime)}
      </span>
    ),
    item.determination_publication_date && (item.determination_url ? (
      <a
        key="decided"
        href={item.determination_url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 underline underline-offset-2 decoration-gray-600/40 hover:decoration-gray-900 hover:text-gray-900"
        aria-label={`Determined ${formatDateMedium(item.determination_publication_date)}: view determination document (opens in a new tab)`}
      >
        Determined {formatDateMedium(item.determination_publication_date)}
        <ExternalLinkIcon className="h-3 w-3" />
      </a>
    ) : (
      <span key="decided">Determined {formatDateMedium(item.determination_publication_date)}</span>
    )),
  ];

  return (
    <article className={`rounded-2xl p-4 sm:p-5 shadow-card ${getOutcomeCardTint(statusInput)}`}>
      <MergerCardFace
        {...statusInput}
        flags={{
          underAppeal: item.under_appeal,
          underJudicialReview: item.under_judicial_review,
          waiver: item.is_waiver,
          refiled: item.is_refiled,
        }}
        name={
          <Link
            to={mergerPath(item.merger_id, item.merger_name)}
            className="hover:text-primary hover:underline underline-offset-2"
          >
            {item.merger_name}
          </Link>
        }
        meta={meta}
      />

      {item.comments && item.comments.length > 0 && (
        <div className="mt-4 rounded-xl bg-white divide-y divide-surface-container-high">
          {item.comments.map((comment, commentIdx) => (
            <div key={commentIdx} className="p-4 sm:p-5">
              <div className="flex items-start gap-4">
                <SectionIcon shape="cookie9" icon={ChatBubbleIcon} tone="deep" />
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
                          className="inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold leading-none bg-surface-container text-gray-700"
                        >
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}
                  {(comment.date || comment.author) && (
                    <p className="mt-3 text-xs text-gray-600">
                      {comment.date && <>Updated {formatDateMedium(comment.date)}</>}
                      {comment.author && <> by {comment.author}</>}
                    </p>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </article>
  );
}

export default Commentary;
