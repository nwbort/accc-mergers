import { Link } from 'react-router';
import SEO from '../components/SEO';
import { CARD } from '../utils/classNames';
import { STATIC_PAGE_META } from '../utils/pageMeta';

// Placeholder until the full year-in-review page lands from its branch,
// which replaces this file outright.
const PAGE_META = STATIC_PAGE_META['/merged'];

export default function Merged() {
  return (
    <>
      <SEO title={PAGE_META.title} description={PAGE_META.description} url="/merged" />
      <div className="max-w-2xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
        <div className={`${CARD} p-8 text-center`}>
          <h1 className="text-3xl font-bold text-gray-900">Australia Merged</h1>
          <p className="mt-2 text-lg text-gray-700">
            Australia&rsquo;s first year of mandatory merger control, in review.
          </p>
          <p className="mt-6 text-base font-semibold text-primary-dark">Coming soon.</p>
          <Link to="/" className="mt-8 inline-block text-sm font-medium text-primary-dark underline">
            Back to the dashboard
          </Link>
        </div>
      </div>
    </>
  );
}
