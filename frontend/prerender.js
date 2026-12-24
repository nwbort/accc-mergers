// Build-time prerendering for every crawlable route.
//
// The frontend is a client-side React SPA: `vite build` emits a single
// `index.html` that every route shares, and the per-page <title>, description
// and <link rel="canonical"> are only injected once JavaScript runs (via
// react-helmet-async in src/components/SEO.jsx). Search engines do most of
// their duplicate-clustering and canonical selection on the *raw* HTML, before
// the deferred render pass — and because every URL returns byte-for-byte
// identical HTML, Google clusters unrelated pages together and picks an
// arbitrary URL as the cluster's canonical (e.g. WA-35022 -> MN-10007).
//
// This Vite plugin fixes that at the source. After the bundle is written it
// stamps a static, differentiated HTML file into `dist/` for every merger,
// party, industry and static route, carrying the correct title, description,
// canonical, Open Graph/Twitter tags, JSON-LD and a real body summary in the
// raw markup. Each file still boots the SPA (the module script is untouched),
// so `createRoot` replaces the prerendered #root on mount and users get the
// full interactive page. Crawlers and users receive the same HTML — no
// cloaking.
//
// Coverage is deliberately wider than the sitemap. `scripts/generate/generate_sitemap.py`
// omits single-merger parties and empty industry nodes to focus crawl budget,
// but those pages are still reachable through in-app links (every party chip on
// a merger page links to one), so crawlers reach them regardless. Prerendering
// them too is what keeps them from re-forming the identical-HTML cluster that
// this plugin exists to break.

import { existsSync, readFileSync, writeFileSync, readdirSync, mkdirSync } from 'node:fs';
import { join, dirname, basename } from 'node:path';
import {
  SITE_URL,
  STATIC_PAGE_META,
  documentTitle,
  industryMeta,
  mergerMeta,
  partyMeta,
  quarterlyMeta,
  serialiseJsonLd,
} from './src/utils/pageMeta.js';
import { industryPath, mergerPath, partyPath } from './src/utils/slug.js';
import { partyShardName } from './src/utils/shard.js';
import { divisionFileName } from './src/utils/industryDivision.js';
import { readIndustryNode } from './src/utils/industryNode.js';
import { PROMO_DISMISSED_PREFIX, PROMO_HIDE_STYLE_ID } from './src/utils/promoDismissal.js';

// Per-merger data files are named by matter id, e.g. MN-01016.json / WA-70017.json.
const MATTER_FILE_RE = /^(MN|WA)-\d+\.json$/i;
const JSON_FILE_RE = /\.json$/i;
// Party records are packed into shard buckets, not one file per party.
const SHARD_FILE_RE = /^shard-[0-9a-f]{2}\.json$/i;

// Cap on how many merger links a party/industry body lists. The busiest
// industry node carries ~66 mergers, so this only bites on pathological cases;
// it exists to stop one outlier node inflating the HTML payload.
const MAX_BODY_LINKS = 100;

// The summary paragraph in an industry or party page's header card.
// IndustryDetail.jsx and PartyDetail.jsx carry the same classes, so the card
// is the same height before and after hydration.
// A party's hand-written description, above that summary (PartyDetail.jsx).
export const DETAIL_DESCRIPTION = 'text-base text-gray-800 mt-4 leading-relaxed';
export const DETAIL_SUMMARY = 'text-sm text-gray-600 mt-3 leading-relaxed';

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// A human-readable date for the body summary, e.g. "15 August 2025". Falls back
// to an empty string when the value is missing or unparseable.
function formatDate(value) {
  if (!value) return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString('en-AU', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  });
}

// ---------------------------------------------------------------------------
// Styling
//
// The prerendered markup is what the user looks at between first paint and
// React mounting — measured at roughly 400ms on a fast connection and about a
// second when the bundles are slow. Unclassed markup spends that window as raw
// browser-default text, which is a visibly broken-looking page, so these
// helpers reuse the same Tailwind classes as the real components.
//
// The class strings are duplicated rather than imported because the components
// build them inside JSX; the goal is only that the static page reads as a
// plausible version of the real one, not that it matches pixel for pixel.
//
// IMPORTANT: Tailwind only emits classes it finds in the files listed under
// `content` in tailwind.config.js. This file is listed there for that reason —
// a class used only here is otherwise purged from the stylesheet and silently
// does nothing.
// ---------------------------------------------------------------------------

const CARD = 'bg-white rounded-2xl shadow-card';
const SECTION_HEADING = 'text-xs font-semibold text-gray-500 tracking-wide';
const PAGE_WRAP = 'max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8';
const LINK = 'text-gray-900 hover:text-primary transition-colors';

function list(items, itemClass = 'text-sm text-gray-700') {
  if (!items.length) return '';
  return `<ul class="space-y-1">${items
    .map((i) => `<li class="${itemClass}">${i}</li>`)
    .join('')}</ul>`;
}

// The 2x4 stat grid the party and industry pages render through DetailStatGrid.
// A zero is a real value there — DetailStatGrid renders "0" rather than hiding
// the card — so only null/undefined/empty count as absent. Dropping zeros here
// would give the prerendered page fewer cards than the hydrated one and shove
// everything below the grid upwards when React mounts.
function statGrid(pairs) {
  const kept = pairs
    .filter(([, v]) => v != null && v !== '')
    .map(([k, v]) => [k, String(v)]);
  if (!kept.length) return '';
  const cards = kept
    .map(
      ([label, value]) =>
        `<div class="bg-white rounded-2xl p-5">` +
        `<p class="${SECTION_HEADING}">${escapeHtml(label)}</p>` +
        `<p class="text-2xl font-bold text-gray-900 mt-1.5 tracking-tight tabular-nums">${escapeHtml(value)}</p>` +
        `</div>`,
    )
    .join('');
  return `<div class="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-6">${cards}</div>`;
}

function section(heading, inner) {
  if (!inner) return '';
  return (
    `<div class="mb-8">` +
    `<h2 class="${SECTION_HEADING} mb-3">${escapeHtml(heading)}</h2>` +
    inner +
    `</div>`
  );
}

// Merger rows appear on both party and industry pages with the same shape.
// Links use the slugged path so internal links point at the canonical URL
// rather than the bare `/mergers/{id}` form, which the SPA only rewrites once
// JavaScript runs and which has no prerendered file of its own.
function mergerLinks(mergers) {
  const rows = mergers.slice(0, MAX_BODY_LINKS).map((m) => {
    const href = mergerPath(m.merger_id, m.merger_name);
    const outcome = m.determination || m.status;
    return (
      `<a href="${escapeHtml(href)}" class="text-base font-semibold ${LINK}">${escapeHtml(m.merger_name)}</a>` +
      (outcome ? `<span class="block text-sm text-gray-500 mt-0.5">${escapeHtml(outcome)}</span>` : '')
    );
  });
  if (!rows.length) return '';
  return (
    `<div class="${CARD} p-5"><ul class="space-y-3">` +
    rows.map((r) => `<li>${r}</li>`).join('') +
    `</ul></div>`
  );
}

function breadcrumbHtml(trail, current) {
  const crumbs = trail.map(
    (c) =>
      `<li><a href="${escapeHtml(c.path)}" class="hover:text-primary transition-colors">${escapeHtml(c.name)}</a></li>`,
  );
  crumbs.push(`<li aria-current="page"><span class="font-medium text-gray-700">${escapeHtml(current)}</span></li>`);
  return (
    `<nav aria-label="Breadcrumb" class="mb-5">` +
    `<ol class="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm text-gray-500">${crumbs.join(
      '<li aria-hidden="true" class="text-gray-300">/</li>',
    )}</ol>` +
    `</nav>`
  );
}

// The page header card, matching the `card-accent` treatment the detail pages
// use (a gradient hairline along the top edge).
function headerCard(title, subtitle, extra = '') {
  return (
    `<div class="${CARD} p-6 mb-6 card-accent">` +
    `<h1 class="text-2xl sm:text-3xl type-emphasized text-gray-900">${escapeHtml(title)}</h1>` +
    (subtitle ? `<p class="text-sm text-gray-500 mt-1">${escapeHtml(subtitle)}</p>` : '') +
    extra +
    `</div>`
  );
}

// The real <Footer>, rendered once per build by src/prerender/renderStatic.jsx
// (see setStaticFooter). Empty until then, and if that renderer fails to load,
// so a rendering problem drops the footer rather than failing the deploy.
let staticFooter = '';

/** Set the footer HTML every prerendered page's chrome carries. */
export function setStaticFooter(html) {
  staticFooter = html || '';
}

// The navbar (renderNavbars in renderStatic.jsx: the real Navbar's markup,
// one copy per highlighted destination), set the same way as the footer. If
// that render fails, a bar holding only the brand stands in, so content still
// sits at the same offset.
let staticNavbars = {};

/** Set the navbar HTML every prerendered page's chrome carries, keyed by path. */
export function setStaticNavbars(navbars) {
  staticNavbars = navbars || {};
}

const FALLBACK_NAVBAR =
  `<nav aria-label="Main" class="fixed top-0 left-0 right-0 z-50 bg-surface-container-low">` +
  `<div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8"><div class="flex justify-between h-16 relative">` +
  `<div class="flex items-center min-w-0"><a href="/" class="flex items-center rounded-full min-w-0">` +
  `<span class="text-lg font-bold text-primary tracking-tight truncate">australian merger tracker</span></a></div>` +
  `</div></div></nav>`;

function staticNavbar(path) {
  return staticNavbars[path] ?? staticNavbars[''] ?? FALLBACK_NAVBAR;
}

// Mirrors App.jsx's shell: the gradient background, the real Navbar's markup
// (staticNavbar, with `path` highlighted when it is a navbar destination) so
// content sits at the same offset and the bar is the same before and after
// React mounts, and room for the phone layout's bottom bar, which App.jsx
// leaves through --bottom-bar. The footer is the real component
// (setStaticFooter): its links are plain ones, so the pages they lead to (the
// author page among them) are linked from the raw HTML of every page.
//
// `page` says whether the body is the page itself, drawn by its own
// components (componentBody, the homepage's dashboard top), or a summary for
// crawlers that looks nothing like the live page (every other body). main.jsx
// holds a real page on screen until the app can replace it in full; a summary
// is hidden from visitors who run JavaScript (the js-app rule in index.css,
// switched on by index.html's head script) and the app mounts at once, so no
// visitor watches one layout swap for another.
function shell(inner, { wrap = true, page = false, path = '' } = {}) {
  return (
    `<div class="min-h-screen gradient-mesh flex flex-col pb-20 md:pb-0">` +
    staticNavbar(path) +
    `<main id="main-content" class="flex-grow pt-16" data-prerendered="${page ? 'page' : 'summary'}">` +
    (wrap ? `<div class="${PAGE_WRAP}">${inner}</div>` : inner) +
    `</main>` +
    staticFooter +
    `</div>`
  );
}

// Bodies rendered into #root so the raw HTML carries unique, crawlable content
// and real internal links. React (createRoot) replaces them wholesale on mount,
// so they never have to match the live DOM — only to be accurate and unique.

export function mergerBody(merger, meta) {
  const stats = [
    ['Status', merger.status],
    ['Determination', merger.accc_determination],
    ['Stage', merger.stage],
    ['Notified', formatDate(merger.effective_notification_datetime)],
  ];

  const parties = (heading, values) =>
    section(heading, values.length ? `<div class="${CARD} p-5">${list(values.map(escapeHtml))}</div>` : '');

  return shell(
    breadcrumbHtml(
      [{ name: 'Home', path: '/' }, { name: 'Mergers', path: '/mergers' }],
      merger.merger_name,
    ) +
      headerCard(
        merger.merger_name,
        merger.merger_id,
        `<p class="text-sm text-gray-600 mt-3">${escapeHtml(meta.description)}</p>`,
      ) +
      statGrid(stats) +
      parties('Acquirers', meta.acquirers) +
      parties('Targets', meta.targets),
  );
}

export function partyBody(party, meta) {
  const roleSections = [
    ['acquirer', 'As acquirer'],
    ['target', 'As target'],
    ['other', 'As other party'],
  ]
    .map(([role, heading]) => section(heading, mergerLinks(party.mergers?.[role] || [])))
    .join('');

  // PartyDetail shows the first MEMBERS_PREVIEW_COUNT members behind a "show
  // more" toggle. Matching that count (and the ABN suffix) keeps the card the
  // same height before and after React mounts, so hydration doesn't shove the
  // rest of the page down.
  const MEMBERS_PREVIEW_COUNT = 3;
  const allMembers = (party.members || []).filter((m) => m?.name);
  const memberRows = allMembers.slice(0, MEMBERS_PREVIEW_COUNT).map((m) => {
    const id = m.identifier
      ? `<span class="text-gray-500"> &middot; ${escapeHtml(
          m.identifier_type ? `${m.identifier_type}: ` : '',
        )}${escapeHtml(m.identifier)}</span>`
      : '';
    return `${escapeHtml(m.name)}${id}`;
  });
  const remaining = allMembers.length - MEMBERS_PREVIEW_COUNT;
  const relatedEntities =
    allMembers.length > 1
      ? `<div class="mt-4">` +
        `<h2 class="${SECTION_HEADING} mb-2">Related parties</h2>` +
        list(memberRows) +
        (remaining > 0
          ? `<p class="text-sm text-primary font-medium mt-2">Show ${remaining} more</p>`
          : '') +
        `</div>`
      : '';

  const stats = [
    ['Total reviews', party.merger_count],
    ['Phase 2 reviews', party.phase_2_count],
    ['Waivers', party.waiver_count],
    ['Under assessment', party.active_count],
  ];

  return shell(
    breadcrumbHtml([{ name: 'Home', path: '/' }, { name: 'Parties', path: '/parties' }], meta.name) +
      headerCard(
        meta.name,
        `${meta.mergerCount} merger${meta.mergerCount !== 1 ? 's' : ''}`,
        (meta.about ? `<p class="${DETAIL_DESCRIPTION}">${escapeHtml(meta.about)}</p>` : '') +
          (meta.summary ? `<p class="${DETAIL_SUMMARY}">${escapeHtml(meta.summary)}</p>` : '') +
          relatedEntities,
      ) +
      statGrid(stats) +
      roleSections,
  );
}

export function industryBody(industry, code, meta) {
  const children = (industry.children || [])
    .filter((c) => c?.code)
    .map((c) => {
      const href = industryPath(c.code, c.name);
      return `<a href="${escapeHtml(href)}" class="text-sm font-medium ${LINK}">${escapeHtml(c.name || c.code)}</a>`;
    });

  const stats = [
    ['Total reviews', industry.count],
    ['Phase 2 reviews', industry.phase_2_count],
    ['Waivers', industry.waiver_count],
    ['Under assessment', industry.active_count],
  ];

  const subtitle =
    `ANZSIC ${meta.levelLabel ? `${meta.levelLabel.toLowerCase()} ` : 'code: '}${code}` +
    ` · ${meta.mergers.length} merger${meta.mergers.length !== 1 ? 's' : ''}`;

  // The ANZSIC ancestors are the crumb trail the real page renders.
  const trail = [
    { name: 'Home', path: '/' },
    { name: 'Industries', path: '/industries' },
    ...(industry.ancestors || []).map((a) => ({
      name: a.name,
      path: industryPath(a.code, a.name),
    })),
  ];

  return shell(
    breadcrumbHtml(trail, meta.name) +
      headerCard(
        meta.name,
        subtitle,
        meta.summary ? `<p class="${DETAIL_SUMMARY}">${escapeHtml(meta.summary)}</p>` : '',
      ) +
      statGrid(stats) +
      section('Sub-industries', children.length ? `<div class="${CARD} p-5">${list(children)}</div>` : '') +
      section('Mergers in this industry', mergerLinks(meta.mergers)),
  );
}

export function quarterlyBody(quarter, meta) {
  // Plain text for the crawler-facing body: commentary's markdown links keep
  // their words, emphasis markers go, and everything is escaped.
  const plain = (md) => md.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/[*_]{1,2}([^*_]+)[*_]{1,2}/g, '$1');
  const points = [
    ...(quarter.findings || []),
    ...(quarter.commentary || []).map((c) => plain(c.commentary)),
  ].map(escapeHtml);
  return shell(
    headerCard(meta.title, '') +
      section('The quarter in brief', `<div class="${CARD} p-5">${list(points)}</div>`),
  );
}

// A page's visible heading: its title, or for a page with only a whole
// documentTitle (the author page), that title without its ' | site' suffix.
export function pageHeading(meta) {
  return meta.title ?? (meta.documentTitle || '').replace(/\s+\|[^|]*$/, '');
}

export function staticBody(meta) {
  return shell(
    headerCard(
      pageHeading(meta),
      '',
      `<p class="text-sm text-gray-600 mt-3">${escapeHtml(meta.description)}</p>`,
    ),
    { path: meta.path },
  );
}

// Where the stamped homepage is written. public/_redirects rewrites / to it
// (see there for why it can't be dist/index.html); a test pins the two.
export const HOME_PAGE_PATH = '/prerendered/home';

// A head script for the prerendered homepage: hides the promos this visitor
// has dismissed before anything is painted. The static page shows promos as a
// first-time visitor sees them, so without it a dismissed banner would show
// until React mounts, then vanish and shift everything below it up. It reads
// the keys PromoStack writes (utils/promoDismissal.js) for the campaigns the
// page was built with, and hides the whole stack if all were dismissed (its
// margin would otherwise remain). PromoStack removes the style once mounted
// (PROMO_HIDE_STYLE_ID), since from then on it leaves dismissed promos out
// itself.
export function promoHideScript(campaigns) {
  if (!campaigns.length) return '';
  const code =
    `(function(){try{var c=${JSON.stringify(campaigns)},d=c.filter(function(x){` +
    `return localStorage.getItem(${JSON.stringify(PROMO_DISMISSED_PREFIX)}+x)});if(!d.length)return;` +
    `var css=d.map(function(x){return '[data-promo-campaign="'+x+'"]'}).join(',')+'{display:none}';` +
    `if(d.length===c.length)css+='[data-promo-stack]{display:none}';` +
    `var s=document.createElement('style');s.id=${JSON.stringify(PROMO_HIDE_STYLE_ID)};s.textContent=css;document.head.appendChild(s)}catch(e){}})();`;
  return `<script>${code.replace(/</g, '\\u003c')}</script>`;
}

// The homepage's raw-HTML body: the top of the dashboard itself (renderHome in
// src/prerender/renderStatic.jsx, passed in as `top`), so what shows before
// React mounts is that part of the real page. Without it (no stats.json, or
// the renderer failed) a plain header stands in. Served at `/` by the rewrite
// in public/_redirects.
export function homeBody(meta, top) {
  return shell(
    top ||
      `<div class="${PAGE_WRAP}">` +
        headerCard(
          'Australian Merger Tracker',
          '',
          `<p class="text-sm text-gray-600 mt-3">${escapeHtml(meta.description)}</p>`,
        ) +
        `</div>`,
    { wrap: false, page: Boolean(top), path: '/' },
  );
}

// A page rendered from its real React component (src/prerender/renderStatic.jsx).
// The component brings its own page wrapper, so only the app chrome is added.
export function componentBody(html, path) {
  return shell(html, { wrap: false, page: true, path });
}

// The hub pages (/mergers, /industries, /parties) draw their lists in the
// browser — search boxes, treemaps, infinite scroll — so their raw HTML used
// to link to nothing. These bodies give crawlers the links: every merger,
// every tagged industry grouped by division, and every party on more than one
// merger (the same cut the sitemap makes; the rest are linked from their
// merger pages).

function hubHeader(meta) {
  return headerCard(meta.title, '', `<p class="text-sm text-gray-600 mt-3">${escapeHtml(meta.description)}</p>`);
}

function linkList(rows) {
  if (!rows.length) return '';
  return `<div class="${CARD} p-5"><ul class="space-y-2">${rows.map((r) => `<li>${r}</li>`).join('')}</ul></div>`;
}

function countSuffix(n, word) {
  return n == null ? '' : `<span class="text-sm text-gray-500"> · ${n} ${word}${n !== 1 ? 's' : ''}</span>`;
}

/** /mergers: every merger, newest first, with its outcome. */
export function mergersHubBody(list, meta) {
  const rows = [...(list || [])]
    .filter((m) => m?.merger_id)
    .sort((a, b) =>
      String(b.effective_notification_datetime || '').localeCompare(String(a.effective_notification_datetime || '')),
    )
    .map((m) => {
      const outcome = m.accc_determination || m.status;
      return (
        `<a href="${escapeHtml(mergerPath(m.merger_id, m.merger_name))}" class="text-sm font-medium ${LINK}">` +
        `${escapeHtml(m.merger_name || m.merger_id)}</a>` +
        (outcome ? `<span class="text-sm text-gray-500"> · ${escapeHtml(outcome)}</span>` : '')
      );
    });
  return shell(hubHeader(meta) + section(`All ${rows.length} mergers, newest first`, linkList(rows)), { path: meta.path });
}

/**
 * /industries: each tagged industry, grouped under its ANZSIC division.
 * `divisionNames` maps a division letter to its name; `divisionOf` is
 * utils/industryDivision.js's rule (passed in so tests can stub it).
 */
export function industriesHubBody(industries, divisionNames, divisionOf, meta) {
  const groups = new Map();
  for (const ind of industries || []) {
    if (!ind?.code) continue;
    const file = divisionOf(ind.code);
    const division = file && divisionNames[file] ? file : null;
    if (!groups.has(division)) groups.set(division, []);
    groups.get(division).push(ind);
  }
  const ordered = [...groups.keys()].sort((a, b) => (a === null) - (b === null) || String(a).localeCompare(String(b)));
  const sections = ordered
    .map((division) => {
      const rows = groups
        .get(division)
        .sort((a, b) => (b.merger_count ?? 0) - (a.merger_count ?? 0) || String(a.name).localeCompare(String(b.name)))
        .map(
          (ind) =>
            `<a href="${escapeHtml(industryPath(ind.code, ind.name))}" class="text-sm font-medium ${LINK}">` +
            `${escapeHtml(ind.name || ind.code)}</a>` +
            countSuffix(ind.merger_count, 'merger'),
        );
      if (division === null) return section('Other industries', linkList(rows));
      const name = divisionNames[division];
      return (
        `<div class="mb-8">` +
        `<h2 class="${SECTION_HEADING} mb-3"><a href="${escapeHtml(industryPath(division, name))}" class="${LINK}">` +
        `${escapeHtml(name)}</a></h2>` +
        linkList(rows) +
        `</div>`
      );
    })
    .join('');
  return shell(hubHeader(meta) + sections);
}

/** /parties: every party on two or more mergers, busiest first. */
export function partiesHubBody(parties, meta) {
  const all = (parties || []).filter((p) => p?.id);
  const rows = all
    .filter((p) => (p.merger_count ?? 0) >= 2)
    .sort((a, b) => (b.merger_count ?? 0) - (a.merger_count ?? 0) || String(a.name).localeCompare(String(b.name)))
    .map(
      (p) =>
        `<a href="${escapeHtml(partyPath(p.id, p.name))}" class="text-sm font-medium ${LINK}">` +
        `${escapeHtml(p.name || p.id)}</a>` +
        countSuffix(p.merger_count, 'merger'),
    );
  return shell(
    hubHeader(meta) +
      section(`Parties to more than one merger (${rows.length} of ${all.length})`, linkList(rows)),
  );
}

// Marks a head tag as one <SEO> also writes. react-helmet-async owns every tag
// carrying it: on mount it keeps an identical one and replaces the rest, where
// an unmarked copy would sit beside Helmet's for good (two canonicals, the
// JSON-LD twice). index.html marks its own the same way, and only those: a
// marked tag <SEO> doesn't write (keywords, author) would be removed on mount.
// pageMeta.test.js checks both. JSON-LD lives in STATIC_PAGE_META, never in
// index.html, which every page is stamped from (the WebSite block is the
// homepage's alone).
const RH = 'data-rh="true"';

// Produce the page HTML by stamping page-specific values into the shared built
// template. Tag-targeted regexes keep this resilient to unrelated changes in
// index.html (hashed script and stylesheet names, etc.).
export function renderPage(template, meta, body) {
  const canonicalUrl = `${SITE_URL}${meta.canonicalPath || meta.path}`;
  const title = escapeHtml(documentTitle(meta));
  const description = escapeHtml(meta.description);
  const type = meta.type || 'website';

  const headExtras = [
    `<link ${RH} rel="canonical" href="${escapeHtml(canonicalUrl)}" />`,
    `<meta ${RH} property="og:locale" content="en_AU" />`,
    meta.image && meta.imageAlt
      ? `<meta ${RH} property="og:image:alt" content="${escapeHtml(meta.imageAlt)}" />`
      : '',
    type === 'article' && meta.publishedTime
      ? `<meta ${RH} property="article:published_time" content="${escapeHtml(meta.publishedTime)}" />`
      : '',
    type === 'article' && meta.modifiedTime
      ? `<meta ${RH} property="article:modified_time" content="${escapeHtml(meta.modifiedTime)}" />`
      : '',
    type === 'article' && meta.section
      ? `<meta ${RH} property="article:section" content="${escapeHtml(meta.section)}" />`
      : '',
    meta.structuredData?.length
      ? `<script ${RH} type="application/ld+json">${serialiseJsonLd(meta.structuredData)}</script>`
      : '',
    standardSiteLinks(meta.path),
    // Anything else one page needs in its head (the homepage's promoHideScript).
    meta.headHtml || '',
  ]
    .filter(Boolean)
    .join('\n    ');

  return template
    .replace(/<title>[\s\S]*?<\/title>/, `<title>${title}</title>`)
    .replace(/<meta[^>]* name="description"[^>]*>/, `<meta ${RH} name="description" content="${description}" />`)
    .replace(/<meta[^>]* property="og:type"[^>]*>/, `<meta ${RH} property="og:type" content="${type}" />`)
    .replace(/<meta[^>]* property="og:title"[^>]*>/, `<meta ${RH} property="og:title" content="${title}" />`)
    .replace(/<meta[^>]* property="og:description"[^>]*>/, `<meta ${RH} property="og:description" content="${description}" />`)
    .replace(/<meta[^>]* property="og:url"[^>]*>/, `<meta ${RH} property="og:url" content="${escapeHtml(canonicalUrl)}" />`)
    .replace(/<meta[^>]* name="twitter:title"[^>]*>/, `<meta ${RH} name="twitter:title" content="${title}" />`)
    .replace(/<meta[^>]* name="twitter:description"[^>]*>/, `<meta ${RH} name="twitter:description" content="${description}" />`)
    .replace(/<meta[^>]* property="og:image" [^>]*>/, (tag) => (meta.image ? `<meta ${RH} property="og:image" content="${escapeHtml(meta.image)}" />` : tag))
    .replace(/<meta[^>]* name="twitter:image"[^>]*>/, (tag) => (meta.image ? `<meta ${RH} name="twitter:image" content="${escapeHtml(meta.image)}" />` : tag))
    .replace(/<\/head>/, `    ${headExtras}\n  </head>`)
    .replace(/<div id="root"><\/div>/, `<div id="root">${body}</div>`);
}

// The site's Standard.site records (docs/atproto.md), as last published by
// scripts/atproto/publish_standard_site.py: {publication, documents}, the
// latter keyed by page path. Null until something has been published.
let standardSite = null;

const STANDARD_SITE_STATE = '../data/processed/atproto_standard_site.json';

export function setStandardSite(state) {
  standardSite = state?.publication?.uri ? state : null;
}

// The <link>s that tie a page to its record. A reader trusts a document record
// only if the page at its path links back to it from the raw HTML, so any page
// whose path has a published document gets one, whatever kind of page it is.
// A page that shows a document but isn't its address (/quarterly, which moves
// on to the next quarter) gets none. The homepage names the publication.
//
// Not marked data-rh: <SEO> doesn't write these, and Helmet would strip them
// on mount from under a reader that runs JavaScript.
export function standardSiteLinks(path) {
  if (!standardSite) return '';
  const documentUri = standardSite.documents?.[path]?.uri;
  if (!documentUri && path !== '/') return '';
  const link = (kind, uri) => `<link rel="site.standard.${kind}" href="${escapeHtml(uri)}" />`;
  return [link('publication', standardSite.publication.uri), documentUri && link('document', documentUri)]
    .filter(Boolean)
    .join('\n    ');
}

// Swap the template's stylesheet <link> for the stylesheet itself, inline.
//
// Only the homepage gets this. Every other page links /static/index-*.css,
// so one download covers a whole visit and every later landing costs only a
// 304; inlined, the ~66 kB stylesheet was 78% of a typical
// party page and was re-sent on every one of ~4,900 pages (issue #1172). The
// homepage is where first paint matters most and where most visits start, so
// it keeps the saved round-trip. `readAsset` takes the href's path (no leading
// slash) and returns the CSS; if the link or the file can't be found the
// template is returned unchanged, still linking the stylesheet.
const STYLESHEET_LINK_RE = /<link rel="stylesheet"[^>]*href="\/([^"]+\.css)"[^>]*>/;

export function inlineStylesheet(template, readAsset) {
  const match = template.match(STYLESHEET_LINK_RE);
  if (!match) return template;
  let css;
  try {
    css = readAsset(match[1]);
  } catch {
    return template;
  }
  // A function replacement, so a `$` in the CSS isn't read as a pattern.
  return template.replace(match[0], () => `<style>${css}</style>`);
}

function readJson(path) {
  return JSON.parse(readFileSync(path, 'utf8'));
}

// `/mergers/MN-1/foo` -> `dist/mergers/MN-1/foo.html`.
//
// A sibling `.html` file, not `foo/index.html`: Cloudflare Pages serves
// `foo.html` at `/foo`, but serves `foo/index.html` only at `/foo/` and
// 308-redirects `/foo` there. Every canonical, sitemap entry and in-app link
// on the site is slashless, so the directory form made each of them point at
// a redirect — and Google, seeing the redirect win, overrode the declared
// canonical with the slashed URL ("Page with redirect" in Search Console).
//
// The root is never written here: dist/index.html is the template every other
// page is stamped from, and the SPA fallback for every URL without a file of
// its own. The stamped homepage goes to HOME_PAGE_PATH instead, which
// public/_redirects rewrites `/` to.
function writePage(outDir, path, html) {
  const outFile = join(outDir, `${path.replace(/^\//, '')}.html`);
  mkdirSync(dirname(outFile), { recursive: true });
  writeFileSync(outFile, html);
}

// Loads src/prerender/renderStatic.jsx through a throwaway Vite SSR server,
// since this Node module can't import JSX itself. Returns null (and the pages
// keep their plain bodies) if that fails, so a rendering problem degrades the
// raw HTML rather than failing the deploy.
async function loadComponentRenderer(root, warn) {
  let server;
  try {
    const [{ createServer }, { default: react }] = await Promise.all([
      import('vite'),
      import('@vitejs/plugin-react'),
    ]);
    server = await createServer({
      root,
      configFile: false,
      logLevel: 'error',
      appType: 'custom',
      plugins: [react()],
      server: { middlewareMode: true, hmr: false, ws: false },
      optimizeDeps: { noDiscovery: true, include: [] },
      // CommonJS, so Node's own loader can't give the pages its named
      // exports (Helmet, HelmetProvider); let Vite transform it instead.
      ssr: { noExternal: ['react-helmet-async'] },
    });
    const mod = await server.ssrLoadModule('/src/prerender/renderStatic.jsx');
    // Separately, so a footer that fails to render costs only the footer.
    let footer = '';
    try {
      footer = mod.renderFooter();
    } catch (err) {
      warn(`prerender: could not render the footer (${err.message}); pages go without it`);
    }
    let navbars = null;
    try {
      navbars = mod.renderNavbars();
    } catch (err) {
      warn(`prerender: could not render the navbar (${err.message}); pages carry only its brand`);
    }
    return { routes: mod.COMPONENT_ROUTES, render: mod.renderStaticRoute, home: mod.renderHome, footer, navbars };
  } catch (err) {
    warn(`prerender: could not load component renderer (${err.message}); those pages keep plain bodies`);
    return null;
  } finally {
    await server?.close();
  }
}

export default function prerenderMergers() {
  let outDir;
  let publicDir;
  let root;
  let written;

  return {
    name: 'prerender-mergers',
    apply: 'build',
    enforce: 'post',
    configResolved(config) {
      outDir = config.build.outDir;
      root = config.root;
      publicDir = config.publicDir;
    },
    buildStart() {
      written = false;
    },
    writeBundle() {
      written = true;
    },
    async closeBundle() {
      // A build that failed before its files were written is closed too, and an
      // error thrown here (there is no index.html to read) would be reported in
      // place of the real one. Not every such failure reaches buildEnd or
      // renderError, so go by whether there is a site to prerender.
      if (!written) return;
      const template = readFileSync(join(outDir, 'index.html'), 'utf8');
      // Loaded first: every page's chrome carries the rendered footer.
      const componentPages = await loadComponentRenderer(root, (msg) => this.warn(msg));
      setStaticFooter(componentPages?.footer);
      setStaticNavbars(componentPages?.navbars);
      const standardSiteFile = join(root, STANDARD_SITE_STATE);
      setStandardSite(existsSync(standardSiteFile) ? readJson(standardSiteFile) : null);
      if (standardSite) {
        // The other half of the publication's verification: its AT-URI as the
        // whole body, no trailing newline.
        mkdirSync(join(outDir, '.well-known'), { recursive: true });
        writeFileSync(join(outDir, '.well-known', 'site.standard.publication'), standardSite.publication.uri);
      }
      const dataDir = join(publicDir, 'data');
      // NOTE: scripts/check_deploy_assets.py derives this same count from the
      // data files, without running a build, to check the deployment against
      // Cloudflare Pages' 20,000-file limit — these pages are over half of it.
      // If you change what gets a page here, update count_deploy_files() too.
      const counts = { mergers: 0, parties: 0, industries: 0, quarters: 0, static: 0 };

      // Reads every *.json in `dir`, maps it through `toPage`, and writes the
      // result. A malformed or unrecognised file is warned about and skipped so
      // one bad record can't fail the build.
      const renderDir = (dir, kind, toPage, fileFilter = JSON_FILE_RE) => {
        let files;
        try {
          files = readdirSync(dir).filter((f) => fileFilter.test(f));
        } catch {
          this.warn(`prerender: no ${kind} data at ${dir}, skipping`);
          return;
        }

        for (const file of files) {
          let page;
          try {
            page = toPage(readJson(join(dir, file)), basename(file, '.json'));
          } catch (err) {
            this.warn(`prerender: skipping ${kind}/${file}: ${err.message}`);
            continue;
          }
          if (!page) continue;
          writePage(outDir, page.meta.path, renderPage(template, page.meta, page.body));
          counts[kind]++;
        }
      };

      renderDir(
        join(dataDir, 'mergers'),
        'mergers',
        (merger) => {
          if (!merger.merger_id || !merger.merger_name) return null;
          const meta = mergerMeta(merger);
          return { meta, body: mergerBody(merger, meta) };
        },
        MATTER_FILE_RE,
      );

      // parties.json is the set of party pages the app actually links to. The
      // pipeline writes detail files without pruning, so ids that have since
      // been folded into a hand-declared canonical group leave a stale file
      // behind. Those pages are unreachable in-app; prerendering them would
      // hand crawlers a differentiated, indexable duplicate of a party that
      // now lives under its group page.
      let livePartyIds = null;
      try {
        const index = readJson(join(dataDir, 'parties.json'));
        livePartyIds = new Set((index.parties || index).map((p) => p.id));
      } catch {
        this.warn('prerender: parties.json unreadable, prerendering every party file');
      }

      // Unlike mergers and industries, parties are packed many-to-a-file into
      // shard buckets (see src/utils/shard.js), so this walks buckets rather
      // than using renderDir's one-file-one-page mapping.
      //
      // It also re-derives each party's bucket with the JS shard function and
      // checks it against the file Python actually wrote it into. That makes
      // the build a cross-language check on the whole real dataset, not just
      // the golden fixture: if the two implementations ever diverge, the SPA
      // would ask for the wrong bucket and every party page would 404 on a
      // site that otherwise built and deployed perfectly happily. Better to
      // fail the build.
      const partiesDir = join(dataDir, 'parties');
      const misfiled = [];
      let partyFiles;
      try {
        partyFiles = readdirSync(partiesDir).filter((f) => SHARD_FILE_RE.test(f));
      } catch {
        partyFiles = [];
        this.warn(`prerender: no party data at ${partiesDir}, skipping`);
      }
      if (partyFiles && !partyFiles.length) {
        this.warn(`prerender: no shard buckets in ${partiesDir}, skipping parties`);
      }
      for (const file of partyFiles || []) {
        let bucket;
        try {
          bucket = readJson(join(partiesDir, file)).parties || {};
        } catch (err) {
          this.warn(`prerender: skipping parties/${file}: ${err.message}`);
          continue;
        }
        for (const [partyId, party] of Object.entries(bucket)) {
          if (partyShardName(partyId) !== file) {
            misfiled.push(`${partyId} is in ${file}, expected ${partyShardName(partyId)}`);
            continue;
          }
          if (livePartyIds && !livePartyIds.has(partyId)) continue;
          try {
            const meta = partyMeta(party, partyId);
            writePage(outDir, meta.path, renderPage(template, meta, partyBody(party, meta)));
            counts.parties++;
          } catch (err) {
            this.warn(`prerender: skipping party ${partyId}: ${err.message}`);
          }
        }
      }
      if (misfiled.length) {
        this.error(
          `prerender: ${misfiled.length} party record(s) are in the wrong shard bucket — ` +
            `scripts/shard.py and src/utils/shard.js disagree. ` +
            `First few: ${misfiled.slice(0, 5).join('; ')}`,
        );
      }

      // industries.json supplies the display name for nodes whose node record
      // carries none, mirroring IndustryDetail.jsx's fallback chain.
      let industryNames = {};
      try {
        const index = readJson(join(dataDir, 'industries.json'));
        const rows = index.industries || index;
        industryNames = Object.fromEntries(rows.map((r) => [r.code, r.name]));
      } catch {
        this.warn('prerender: industries.json unreadable, falling back to detail-file names');
      }

      // Industry nodes are packed one file per ANZSIC division (see
      // src/utils/industryDivision.js), so this walks files-of-nodes rather
      // than using renderDir's one-file-one-page mapping — the same shape as
      // the party shard walk above.
      //
      // It also re-derives each node's division file with the JS lookup and
      // checks it against the file Python actually wrote it into, making the
      // build a cross-language check over the whole real tree rather than just
      // the golden fixture. If the two tables diverge the SPA asks for the
      // wrong division file and every industry page 404s on a site that
      // otherwise built perfectly happily. Better to fail the build.
      const industriesDir = join(dataDir, 'industries');
      const misplaced = [];
      let divisionFiles;
      try {
        divisionFiles = readdirSync(industriesDir).filter((f) => JSON_FILE_RE.test(f));
      } catch {
        divisionFiles = [];
        this.warn(`prerender: no industry data at ${industriesDir}, skipping`);
      }
      for (const file of divisionFiles) {
        let payload;
        try {
          payload = readJson(join(industriesDir, file));
        } catch (err) {
          this.warn(`prerender: skipping industries/${file}: ${err.message}`);
          continue;
        }
        for (const code of Object.keys(payload.nodes || {})) {
          // Codes outside the ANZSIC tree are placed by the same rule, so
          // they check the same way — divisionFileName is the whole placement
          // contract, orphan fallback included.
          if (divisionFileName(code) !== file) {
            misplaced.push(`${code} is in ${file}, expected ${divisionFileName(code)}`);
            continue;
          }
          try {
            const industry = readIndustryNode(payload, code);
            const meta = industryMeta(industry, code, industryNames[code]);
            writePage(outDir, meta.path, renderPage(template, meta, industryBody(industry, code, meta)));
            counts.industries++;
          } catch (err) {
            this.warn(`prerender: skipping industry ${code}: ${err.message}`);
          }
        }
      }
      if (misplaced.length) {
        this.error(
          `prerender: ${misplaced.length} industry node(s) are in the wrong division file — ` +
            `scripts/industry_division.py and src/utils/industryDivision.js disagree. ` +
            `First few: ${misplaced.slice(0, 5).join('; ')}`,
        );
      }

      // One page per published quarter, /quarterly/26Q3. /quarterly itself
      // shows the latest and declares that quarter's page canonical, so the
      // report is indexed once, at an address that never changes what it shows.
      let latestQuarter = null;
      try {
        const quarters = readJson(join(dataDir, 'quarterly.json')).quarters || [];
        for (const quarter of quarters) {
          const meta = quarterlyMeta(quarter);
          writePage(outDir, meta.path, renderPage(template, meta, quarterlyBody(quarter, meta)));
          counts.quarters++;
        }
        latestQuarter = quarters[quarters.length - 1] || null;
      } catch (err) {
        this.warn(`prerender: skipping quarterly reports: ${err.message}`);
      }

      // The hub pages' data.
      const hubData = (file, key) => {
        try {
          const json = readJson(join(dataDir, file));
          return key ? json[key] : json;
        } catch (err) {
          this.warn(`prerender: ${file} unreadable (${err.message}), hub page keeps its plain body`);
          return null;
        }
      };
      const divisionNames = {};
      for (const file of divisionFiles) {
        try {
          const payload = readJson(join(industriesDir, file));
          const name = payload?.nodes?.[payload.division]?.name;
          if (payload?.division && name) divisionNames[basename(file, '.json')] = name;
        } catch {
          // Already warned about when the industry pages were written.
        }
      }
      const staticBodyFor = (path, meta) => {
        if (componentPages?.routes.includes(path)) {
          const data =
            path === '/commentary' ? { commentary: hubData('commentary.json') }
              : path === '/faq' ? { faq: hubData('faq.json') }
                : {};
          try {
            const html = componentPages.render(path, data);
            if (html) return componentBody(html, path);
          } catch (err) {
            this.warn(`prerender: rendering ${path} from its component failed (${err.message}), using plain body`);
          }
        }
        if (path === '/mergers') {
          const list = hubData('mergers/list.json', 'mergers');
          if (list) return mergersHubBody(list, meta);
        }
        if (path === '/industries') {
          const industries = hubData('industries.json', 'industries');
          if (industries) return industriesHubBody(industries, divisionNames, (code) => basename(divisionFileName(code), '.json'), meta);
        }
        if (path === '/parties') {
          const parties = hubData('parties.json', 'parties');
          if (parties) return partiesHubBody(parties, meta);
        }
        return staticBody(meta);
      };

      for (const [path, base] of Object.entries(STATIC_PAGE_META)) {
        if (path === '/') {
          let top = '';
          try {
            if (componentPages?.home) top = componentPages.home(readJson(join(dataDir, 'stats.json')));
          } catch (err) {
            this.warn(`prerender: homepage dashboard not rendered (${err.message}); it keeps only its links`);
          }
          const campaigns = [...top.matchAll(/data-promo-campaign="([^"]+)"/g)].map((m) => m[1]);
          const meta = { ...base, path, headHtml: promoHideScript(campaigns) };
          const homeTemplate = inlineStylesheet(template, (file) => readFileSync(join(outDir, file), 'utf8'));
          if (homeTemplate === template) this.warn('prerender: stylesheet not inlined into the homepage; it links it instead');
          writePage(outDir, HOME_PAGE_PATH, renderPage(homeTemplate, meta, homeBody(meta, top)));
          counts.static++;
          continue;
        }
        let meta = { ...base, path };
        if (path === '/quarterly' && latestQuarter) {
          const latest = quarterlyMeta(latestQuarter);
          meta = { ...latest, path, canonicalPath: latest.path };
          writePage(outDir, path, renderPage(template, meta, quarterlyBody(latestQuarter, meta)));
          counts.static++;
          continue;
        }
        writePage(outDir, path, renderPage(template, meta, staticBodyFor(path, meta)));
        counts.static++;
      }

      const total = Object.values(counts).reduce((a, b) => a + b, 0);
      this.info(
        `prerender: wrote ${total} page(s) — ${counts.mergers} merger, ` +
          `${counts.parties} party, ${counts.industries} industry, ${counts.quarters} quarterly, ` +
          `${counts.static} static`,
      );
    },
  };
}
