import ReactMarkdown from 'react-markdown';
import { Link } from 'react-router';
import ErrorMessage from '../components/ErrorMessage';
import LoadingSpinner from '../components/LoadingSpinner';
import SEO from '../components/SEO';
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
        <section key={id} id={id} aria-labelledby={`${id}-heading`} className="scroll-mt-20">
          <h2
            id={`${id}-heading`}
            className="text-lg sm:text-xl font-bold tracking-tight text-gray-900 mb-2"
          >
            {question}
          </h2>
          <div className="space-y-3 text-gray-700 leading-relaxed">
            {answer.map((paragraph) => (
              <p key={paragraph}>
                <ReactMarkdown components={ANSWER}>{paragraph}</ReactMarkdown>
              </p>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

export default function Faq() {
  const [cacheKey, url] = faqFetch();
  const { data, loading, error } = useFetchData(url, { cacheKey });
  // No fade over this page's own prerendered HTML on first load (useFadeIn).
  const fadeIn = useFadeIn();

  return (
    <>
      <SEO title={PAGE_META.title} description={PAGE_META.description} url="/faq" />

      <div className={`max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-8${fadeIn}`}>
        <header className="mb-8">
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-gray-900">
            Questions
          </h1>
          <p className="mt-2 text-gray-600">
            How the site works. For what the ACCC does and when, the{' '}
            <Link to="/analysis" className={LINK}>
              analysis
            </Link>{' '}
            is the better place to start.
          </p>
        </header>

        {loading && <LoadingSpinner />}
        {error && <ErrorMessage message={error} />}
        {data && <FaqList items={data.items} />}

        <p className="mt-10 text-sm text-gray-500">
          Something missing?{' '}
          <Link to="/feedback" className={LINK}>
            Tell me
          </Link>{' '}
          and it can go on this page.
        </p>
      </div>
    </>
  );
}
