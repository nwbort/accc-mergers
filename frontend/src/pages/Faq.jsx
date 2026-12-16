import ReactMarkdown from 'react-markdown';
import { Link } from 'react-router';
import ErrorMessage from '../components/ErrorMessage';
import LoadingSpinner from '../components/LoadingSpinner';
import SEO from '../components/SEO';
import { CARD } from '../utils/classNames';
import { useFetchData } from '../hooks/useFetchData';
import { faqFetch } from '../utils/pageData';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import { useFadeIn } from '../hooks/useFadeIn';

// Title and description live in the shared table so this page and the
// build-time prerenderer emit the same <head>.
const PAGE_META = STATIC_PAGE_META['/faq'];

const LINK =
  'text-primary hover:text-primary-dark font-medium hover:underline transition-colors';

/**
 * Answers are markdown from `data/processed/faq.json`, so a link to another
 * page on the site is written as a plain markdown link and still routes
 * without a page load.
 */
const ANSWER = {
  a: ({ href, children }) =>
    href?.startsWith('/') ? (
      <Link to={href} className={LINK}>
        {children}
      </Link>
    ) : (
      <a href={href} target="_blank" rel="noopener noreferrer" className={LINK}>
        {children}
      </a>
    ),
};

/**
 * The questions themselves, split out so the build-time prerenderer renders
 * the same markup the page does (src/prerender/renderStatic.jsx).
 *
 * Each is its own section with an id, so a link can land on one —
 * `/faq#follow-a-merger` is what the Australia Merged deck points at.
 */
export function FaqList({ items = [] }) {
  return (
    <div className="space-y-8">
      {items.map(({ id, question, answer }) => (
        <section
          key={id}
          id={id}
          aria-labelledby={`${id}-heading`}
          className={`${CARD} p-8 scroll-mt-20`}
        >
          <h2
            id={`${id}-heading`}
            className="group text-xl font-semibold text-gray-900 mb-4"
          >
            {question}
            <a
              href={`#${id}`}
              aria-label={`Link to this question: ${question}`}
              className="ml-2 text-gray-300 hover:text-primary focus-visible:text-primary opacity-0 group-hover:opacity-100 focus-visible:opacity-100 transition-opacity"
            >
              #
            </a>
          </h2>
          <div className="space-y-4 text-gray-700 leading-relaxed">
            {/* ReactMarkdown writes each paragraph's own <p>. Wrapped in
                another <p>, the nesting is invalid HTML: the browser splits it
                into empty paragraphs when it parses the prerendered page, and
                the page jumped when the app replaced it. */}
            {answer.map((paragraph) => (
              <ReactMarkdown key={paragraph} components={ANSWER}>{paragraph}</ReactMarkdown>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

/**
 * The whole page body below <head>: heading, questions and closing line. The
 * build-time prerenderer renders this (src/prerender/renderStatic.jsx), so the
 * static HTML is the page itself rather than just its cards — main.jsx holds
 * it on screen until the app mounts, and a body without the page's wrapper and
 * <h1> would visibly jump when React replaced it.
 */
export function FaqPage({ items, loading = false, error = null }) {
  // No fade over this page's own prerendered HTML on first load (useFadeIn).
  const fadeIn = useFadeIn();

  return (
    <div className={`max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8${fadeIn}`}>
      <header className="mb-8">
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-gray-900">
          Frequently Asked Questions
        </h1>
      </header>

      {loading && <LoadingSpinner />}
      {error && <ErrorMessage message={error} />}
      {items && <FaqList items={items} />}

      <p className="mt-8 text-gray-700">
        Any more questions?{' '}
        <Link to="/feedback" className={LINK}>
          Let me know
        </Link>
        .
      </p>
    </div>
  );
}

export default function Faq() {
  const [cacheKey, url] = faqFetch();
  const { data, loading, error } = useFetchData(url, { cacheKey });

  return (
    <>
      <SEO title={PAGE_META.title} description={PAGE_META.description} url="/faq" />
      <FaqPage items={data?.items} loading={loading} error={error} />
    </>
  );
}
