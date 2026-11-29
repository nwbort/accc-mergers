import { Link } from 'react-router';
import { FaArrowLeft } from 'react-icons/fa';
import SEO from '../components/SEO';
import { STATIC_PAGE_META } from '../utils/pageMeta';

// Placeholder until the full year-in-review page lands from its branch,
// which replaces this file outright. Styled after that deck's opening card;
// its Material 3 colour and shape tokens aren't on main yet, so the values
// are inlined here.
const PAGE_META = STATIC_PAGE_META['/merged'];

export default function Merged() {
  return (
    <>
      <SEO title={PAGE_META.title} description={PAGE_META.description} url="/merged" />
      <div className="-mt-16 bg-[#eff5f0] pt-16 text-[#2b3530]">
        <section className="flex min-h-[calc(100svh-4rem)] flex-col items-center justify-center px-4 pb-24 pt-14 sm:px-6">
          <article className="mx-auto w-full min-w-0 max-w-2xl rounded-[2rem] bg-[#335145] p-6 text-white sm:p-10">
            <p className="mb-4 text-sm font-semibold opacity-80">Year in review</p>
            <h1 className="mb-3 text-[clamp(2.25rem,9vw,3.5rem)] font-bold leading-[0.98] tracking-tight text-balance">
              Australia Merged
            </h1>
            <p className="mb-3 text-lg font-medium sm:text-xl">
              Australia&rsquo;s first year of mandatory merger control, in review
            </p>
            <p className="mt-4 text-lg font-medium sm:text-xl">Coming soon</p>
          </article>
          {/* Under the sheet, as the deck puts its own controls. */}
          <Link
            to="/"
            className="mt-7 inline-flex items-center gap-2.5 text-sm font-semibold text-[#57615c] hover:text-[#2b3530]"
          >
            <FaArrowLeft aria-hidden="true" />
            Back to the dashboard
          </Link>
        </section>
      </div>
    </>
  );
}
