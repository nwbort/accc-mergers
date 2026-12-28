# ACCC Merger Tracker

A public-facing web application for tracking Australian Competition and Consumer Commission (ACCC) merger reviews. Live at https://mergers.fyi.

## Architecture

Fully static — no backend server. Cloudflare Pages serves the React SPA plus generated JSON data files (built by Pages from each push, or by `deploy-site.yml` once `PAGES_DEPLOY_FROM_ACTIONS` is set; the mirrored PDFs come from R2 while the `PDFS` binding in `wrangler.toml` is on, else with the deployment — see [`docs/deployment.md`](docs/deployment.md#who-deploys-the-site)). Data is refreshed by `pipeline.yml`, which scrapes, extracts, and regenerates the static JSON files several times a day (plus on-demand via an email-triggered `repository_dispatch`) and commits the result, triggering auto-deploy.

### Frontend (`frontend/`)

- **React 19** SPA with **React Router 8** for client-side routing
- **Vite 7** build tool, **Tailwind CSS 3** for styling
- **Chart.js 4** for data visualizations
- **date-fns 4** for date manipulation
- Static JSON files in `public/data/` serve as the "API"

### Data Pipeline (`scripts/`)

- **Python 3.11/3.12** scripts for scraping, extracting, and generating data
  (most workflows, `pipeline.yml` and `test.yml` among them, pin 3.11;
  `check-deploy-assets.yml` and `scrape-tribunal.yml` pin 3.12)
- `scrape/scrape.py` → `extract_mergers.py` → `generate/generate_static_data.py`
- `scripts/` is a package: entry points run as `python -m scripts.…` from the
  repo root, never by file path (the modules import each other absolutely)
- Dependencies (`scripts/requirements.txt`): beautifulsoup4, lxml, requests,
  curl_cffi, markdownify, pdfplumber, cryptography, pytesseract, pillow,
  reportlab

### Cloudflare Workers (`workers/`)

One directory per Worker, each named after the Worker it deploys (the directory name matches `name` in its `wrangler.toml`). Both deploy via wrangler, by hand or from GitHub (`deploy-workers.yml`) — see [`workers/README.md`](workers/README.md).

- `workers/mergers-digest-signup/` — public HTTP API: digest email signup (validates Cloudflare Turnstile tokens, adds to a Resend audience; the Android and iOS apps' `POST /app-signup` instead emails a signed link to confirm, double opt-in, since an app can't show Turnstile) and `POST /feedback` writes to the `mergers-feedback` D1 database; `POST /event` bumps an aggregate, per-day feature-usage counter in the same database (`utils/trackEvent.js`); `POST /push/topics` subscribes a browser's FCM token to the topics for what it follows, for browser notifications, keeping nothing (`src/push.js`). Also holds the API's key-admin script, whose keys are in that database (`scripts/api-keys.mjs`, `npm run api-key:create`)
- `workers/accc-register-watcher/` — Email Worker bound to a mailbox subscribed to the ACCC's register update mailing list; fires a `repository_dispatch` (`new_merger_detected`) to trigger `pipeline.yml` immediately on each email. See its README for the Cloudflare Email Routing setup

### ATmosphere publishing (`atproto/`, `scripts/atproto/`)

The register is republished into the AT Protocol network — the same network
Bluesky runs on — as typed records anything else can read without scraping.
Four independent pieces, all inert until configured, on the ntfy principle (no
secret means skip, not fail). See [`docs/atproto.md`](docs/atproto.md).

- **The handle.** `scripts/build.sh` writes `dist/.well-known/atproto-did` from
  the DID in `atproto/identity.json`, making `mergers.fyi` usable as an ATProto
  handle. Generated rather than committed, and only when a DID is set: a 200
  carrying a DID that resolves to nothing is worse than a 404. `atproto/identity.json`
  therefore reaches the deployment, so it is in the Pages **build watch paths** —
  see [`docs/deployment.md`](docs/deployment.md#dashboard-settings).
- **Lexicons and records.** `fyi.mergers` is `mergers.fyi` reversed, so
  `fyi.mergers.matter` is a name only this site can answer for. One record per
  matter, keyed by the ACCC's own identifier, so a matter is addressable as
  `at://{did}/fyi.mergers.matter/MN-01016` without a lookup. Built from the
  generated detail files the site itself serves, so the two can't drift.
  Date-shaped fields are published as `YYYY-MM-DD`, never as the pipeline's
  midday-UTC storage form; `indexedAt` is the only datetime and only moves when
  the matter does, which is what makes the incremental publish possible.
- **Bluesky posts.** Deliberately narrow (arrival, a notification held
  materially incomplete — only while it still is — its assessment
  recommencing once the parties supply what was missing — only for a matter
  announced as notified before the hold — phase 2 referral,
  determination, public benefit application and determination, cessation,
  Tribunal/Federal Court review and the Tribunal's decision, and a remedy
  offer made after filing — not one filed with the notification). Needs
  `ATPROTO_POST_ENABLED` on top of the credentials, and the first *enabled* run
  seeds rather than posts, so switching it on can't replay the back catalogue.
  Posted from `post-milestones.yml` after the pipeline, not from the pipeline
  itself. A re-filed notification (a pair in `related_mergers.json`) arrives
  as "Refiled with the ACCC", with a line naming the earlier matter and its
  own amber card; since the pair is only found by the related-mergers detector
  after the pipeline's commit, the arrival of a matter that detector suggests
  or that was just merged is held (`scripts/atproto/refile_hold.py`): until
  the data is regenerated with the pair, or for `REFILE_HOLD_SECONDS`
  (default 120) of an unreviewed suggestion, after which it goes out plain.
  Shared by the LinkedIn posters. See [`docs/atproto.md`](docs/atproto.md#refiles).

- **Standard.site records.** One `site.standard.publication` for the site and a
  `site.standard.document` per quarterly report, for ATmosphere reading apps
  and Bluesky's richer link cards. Needs `ATPROTO_STANDARD_SITE_ENABLED`.
  `standard_site.py` says what is a document (`SOURCES`);
  `publish_standard_site.py` writes them in `pipeline.yml` and records them in
  `data/processed/atproto_standard_site.json`, from which `prerender.js` writes the
  verification links (`/.well-known/site.standard.publication` and `<link>`
  tags). See [`docs/atproto.md`](docs/atproto.md#4-standardsite-records).

### LinkedIn posting (`scripts/linkedin/`)

The same milestones as the Bluesky poster, chosen by the same
`post_bluesky.milestones()`, posted to the LinkedIn company page through a
Make.com scenario, not LinkedIn's own API (which this project does not use):
`webhook.py` (`LINKEDIN_WEBHOOK_URL`) POSTs each milestone as JSON to the
scenario, which holds the LinkedIn connection (a webhook, not RSS, because a
webhook only spends Make credits when called). Failing that,
`share_links.py` (`LINKEDIN_SHARE_LINKS`) pushes each milestone to a phone
over ntfy as a LinkedIn composer link to post by hand. Both share a seeded
state file (`data/processed/linkedin_posts.json`), only one acts (the webhook
wins), and both are inert without their secrets. `digest.py` posts the
weekly digest (its own headline over the email's lede, linking to /digest) through the
same webhook, from `send-weekly-email.yml` after a production send only —
never a test send or dry run. `text.py` holds the post's
wording, including LinkedIn's "little" text-format escaping, which Make's
LinkedIn module needs. A webhook post's thumbnail is its own card, the one
its Bluesky post carries (`card_image.render_card`, at 2x), sent base64 in
the payload (`image_base64`) for Make to upload, never committed or deployed.
The site's own links unfurl with a generic card
for the matter's latest milestone — 18 committed PNGs in `frontend/public/og/` (plus
Phase 2 variants of the two clearance cards, `PHASE_2_CARDS`),
drawn by `scripts/generate/og_cards.py`, which also writes each detail file's
`og_card` for the Pages Function, prerenderer and SPA to read. The same module
draws whole-page cards (`PAGE_CARDS`: /digest, /current-status, /phase-2,
/stats, and /nick-twort with its portrait from
`scripts/generate/og_assets/`, named in `STATIC_PAGE_META`). /merged is the
one page card that is not a status card: it is a look rather than a page, so
`scripts/generate/merged_og.py` draws it in the deck's own Material shapes —
the same radius-by-angle functions as `frontend/src/utils/materialShapes.js`,
over the opening card's green, with one refused red among the clearances. No
figures on it, since the card is redrawn by hand and a number baked into a
shared image goes stale where nobody is looking and one per quarterly report
(`og/quarterly/26q3.png`, drawn with the PDFs by `quarterly-report.yml`). The links are
sent by `post-milestones.yml` after the pipeline finishes, once the live
site serves that run's data, because LinkedIn caches whatever it scrapes first. See [`docs/linkedin.md`](docs/linkedin.md).

### Cloudflare Pages Functions (`functions/`)

Run on the Pages project alongside the SPA, not as standalone Workers. Pages requires this directory at the build root, so it stays out of `workers/`. Currently the PDF viewer wrapper for `/mergers/{matter}/*.pdf` (which reads the file from the R2 bucket bound as `PDFS` if there is one, else from the deployment, and also redirects a retired duplicate's old path to the copy that replaced it; see `scripts/document_versions.py`), the Open Graph page served to link-preview bots on merger detail URLs, and the Function serving the API.

### API (`functions/data/api/`)

One endpoint for clients who want the register as data:
`/data/api/v1/mergers` (no extension; served from `mergers.json`, whose own URL
404s), the merger list's entries plus a condensed
pre-notification estimate (`{kind, start_date, confidence}`, never the raw
bounds or witnesses). The file is static, written by
`scripts/generate/static_data/outputs/api.py`; the Pages Function checks
`Authorization: Bearer <key>` against `api_keys` in the `mergers-feedback` D1
database (bound as `API_DB` in the root `wrangler.toml`) and counts each request
per client per day in `api_usage` — a count only, no IP or per-request record.
Whether a key is required is `API_REQUIRE_KEY` in the root `wrangler.toml`:
currently `"true"` (a key is required; `"false"` opens it, and keyless requests
then count as `(open)`), and anything else, including leaving it out, requires one. While required it fails closed
(`503`) without the binding. `v1` only grows: `API_ENTRY_KEYS`
pins its fields, so a new `list.json` field fails a test until someone decides
whether the API should carry it. The condensed estimate has one implementation,
`pre_notification_summary` in `scripts/generate/static_data/prenotification.py`:
generation attaches it to each notification as `pre_notification_summary`, and
the API, the detail page (`PreNotificationEstimate`, and the last row of its event
timeline) and the CLI bundle all read
that field rather than computing it. See [`docs/api.md`](docs/api.md).

## Project Structure

Top level:

```
.
├── frontend/                 # React SPA (the deployed site)
├── scripts/                  # Python data pipeline + its tests
├── data/                     # Scraped/processed data (the "database")
├── workers/                  # Standalone Cloudflare Workers, one dir per Worker
├── functions/                # Cloudflare Pages Functions (must stay at root)
├── atproto/                  # ATProto identity + the fyi.mergers.* lexicons
├── wrangler.toml             # Cloudflare *Pages* project config (must stay at root)
├── LICENSE                   # MIT: the code
├── LICENSE-DATA              # CC BY 4.0: this project's own data (generated + curated, and
│                             #   the ATProto records). data/raw/ is third-party material
│                             #   outside both licences — see data/raw/NOTICE.md
├── docs/                     # Deployment, walkthrough, ADRs, accessibility, atproto, api
└── fixtures/                 # Cross-language test fixtures
    ├── slug-cases.json       # Golden fixture pinning slugify() across all 3 impls
    ├── shard-cases.json      # Golden fixture pinning the party shard hash across both impls
    │                         #   (the Android and iOS apps test against copies: change those too)
    ├── industry-division-cases.json  # Golden fixture pinning which industries/ file
    │                         #   an ANZSIC code is packed into, across both impls
    │                         #   (the Android and iOS apps test against copies: change those too)
    └── extension-title-cases.json  # Golden fixture pinning how an event title reads as a
                              #   timeline extension (days, reason), across both impls
```

Frontend:

```
frontend/src/
├── main.jsx              # React root. A prerendered body that is the page itself
│                         #   (<main data-prerendered="page">: the homepage's dashboard top and the
│                         #   pages rendered from their own components) is held until preloadRoute
│                         #   has the page's chunk and first-render data, then the app mounts in a
│                         #   transition, so the static HTML gives way to the page, not a spinner.
│                         #   Any other prerendered body is only a summary for crawlers: index.css
│                         #   hides it from visitors running JavaScript (the js-app class index.html
│                         #   sets before first paint) and the app mounts at once, so no reader
│                         #   watches one layout swap for another.
│                         #   That first render going straight to the page leans on a React
│                         #   internal: utils/lazyChunk.js tags each chunk's promise fulfilled, as React
│                         #   tags the promises it tracks, and React reads the tag. jsdom can't
│                         #   show the difference, so after upgrading React, load a prerendered
│                         #   page on a throttled connection in Chromium and check no spinner
│                         #   flashes between the static page and the app
├── App.jsx               # Router + layout (Navbar, Footer, KeyboardShortcutsHelp)
├── routes.js             # Every route and its code-split page (+ any data its first render
│                         #   waits on), read by App.jsx's <Routes> and by preloadRoute
├── overlays.js           # CommandPalette, KeyboardShortcutsHelp and NotificationPanel, each in
│                         #   its own chunk (utils/lazyChunk.js, as the pages are), fetched in
│                         #   the background once the first page is in. Render one with
│                         #   components/LazyOverlay; importing it directly puts it back in the
│                         #   initial bundle
├── config.js             # API endpoint constants, SUBSCRIBE_ENDPOINT, TURNSTILE_SITE_KEY
├── pages/                # Route components
│   ├── Dashboard.jsx     # /
│   ├── Mergers.jsx       # /mergers. Loads the whole list once (mergers/list.json) and
│                         #   searches/filters/sorts it client-side. Cards by default
│                         #   (MergerListCard), or a compact table (MergerListTable); the
│                         #   choice is a per-reader localStorage preference
│                         #   (utils/mergerListView.js), not a URL param. Infinite scroll,
│                         #   50 at a time
│   ├── MergerDetail.jsx  # /mergers/:id and /mergers/:id/:slug. A hero in the matter's
│                         #   colour with every action a pill (Track, Share, ACCC register,
│                         #   determination), the assessment clock joined beneath it, then
│                         #   two columns from lg: the story (callouts, commentary, the
│                         #   description behind "Read more", the ACCC sections, the event
│                         #   timeline) and the record (MergerComingUp, MergerAtAGlance,
│                         #   parties, industries). The record is two grid items, so the
│                         #   source order is the reading order at every width, and is the
│                         #   order a phone stacks it in: coming up and at a glance, the
│                         #   story, then parties and industries (from lg the story spans
│                         #   the record's two rows). No CSS `order`: it would part what a
│                         #   keyboard or screen reader meets from what is shown. Similar
│                         #   mergers close the page as list cards (SimilarMergerCards)
│   ├── Industries.jsx    # /industries (not in the navbar; reachable from the command
│                         #   palette and the `g i` shortcut)
│   ├── IndustryDetail.jsx # /industries/:code and /industries/:code/:slug
│   ├── Parties.jsx       # /parties (not in the navbar; reachable from the command palette)
│   ├── PartyDetail.jsx   # /parties/:id and /parties/:id/:slug. An id with no party (its page
│                         #   went when it was grouped) goes to /parties; there are no
│                         #   per-party rules in public/_redirects
│   ├── Commentary.jsx    # /commentary
│   ├── Digest.jsx        # /digest
│   ├── Statistics.jsx    # /stats ("Stats" in the navbar; /analysis 301s here)
│   ├── CurrentStatus.jsx # /current-status (recent decision times vs the all-time
│                         #   baseline). Deliberately bare: the two medians, each
│                         #   coloured by whether it is running slower or faster than
│                         #   usual, the pre-notification average, a share-concluded
│                         #   curve per matter type over the selected window, the
│                         #   dashboard's four closing cards (components/
│                         #   OutcomeSummaryCards: phase 1 speed and the phase 1,
│                         #   phase 2 and waiver determinations) cut to the same
│                         #   window, and the trend chart. No methodology copy — see the generator
│                         #   docstrings
│   ├── Quarterly.jsx     # /quarterly (not in the navbar; command palette and `g q`).
│                         #   One calendar quarter against the one before, from
│                         #   quarterly.json: volume, clearance rates, timing
│                         #   histograms, pre-notification estimates, industries,
│                         #   Tribunal reviews and every post-phase-1 milestone.
│                         #   /quarterly/26Q3 is one quarter (prerendered, its own
│                         #   canonical, in the sitemap); /quarterly shows the latest
│                         #   with its canonical on that quarter's dated URL, and is
│                         #   not in the sitemap. Each quarter links its PDF
│                         #   (data/reports/, below)
│   ├── Merged.jsx        # /merged and /merged/{n} — Australia Merged, the year in
│                         #   review (not in the navbar; command palette and `g y`).
│                         #   The card number in the path is written with
│                         #   history.replaceState, never a router navigation: a
│                         #   pathname change is what ScrollToTop answers by scrolling
│                         #   to the top, which would walk the deck back to card 1.
│                         #   A deck of tonal cards
│                         #   in the Android app's Material 3 Expressive language, five
│                         #   of them guess-the-answer. Draws whatever merged.json says:
│                         #   no figures and no sentences of its own. The document is the
│                         #   scroll container (`.merged-snap` on <html> while the page is
│                         #   mounted) because the page sits inside App's navbar/footer
│                         #   layout; no auto-advance, since a timed deck of numbers is
│                         #   both a WCAG 2.2.1 failure and unreadable.
│                         #   Counting cards are scoped to matters *filed* in the year and
│                         #   narrative ones to what *happened* in it — except phase 2, which
│                         #   counts what reached it during the year, or it drops the two
│                         #   matters the deck talks about most and disagrees with the
│                         #   refusals card. A quiz whose options arrive ranked has them
│                         #   scrambled by a digest — stable across runs, so the pipeline
│                         #   sees no diff — and never leads with its own answer
│   ├── Phase2.jsx        # /phase-2
│   ├── RefiledNotifications.jsx # /refiled-notifications
│   ├── NickTwort.jsx     # /nick-twort
│   ├── Faq.jsx           # /faq — questions about using the site, drawn from
│                         #   data/processed/faq.json (hand-written; outputs/faq.py
│                         #   checks and copies it). Not in the navbar: the command
│                         #   palette and the footer reach it, and /merged's "your
│                         #   year" card links to #follow-a-merger
│   ├── PrivacyPolicy.jsx # /privacy
│   ├── Copyright.jsx     # /copyright
│   ├── Feedback.jsx      # /feedback
│   └── NotFound.jsx      # * (404)
├── components/           # Reusable components, flat (no subdirectories but __tests__/).
│                         #   Deliberately not enumerated here — `ls` is accurate and
│                         #   this list was not. The ones worth knowing before you
│                         #   add another:
│                         #   - Layout/chrome: Navbar (M3 top app bar; at phone
│                         #     widths its links move to a bottom navigation bar,
│                         #     as the Android app's tabs, with the rest under a
│                         #     "More" sheet, and it publishes --bottom-bar so
│                         #     App.jsx and FeedbackPopup leave room), Footer,
│                         #     Breadcrumb, SEO, ScrollToTop, ErrorBoundary,
│                         #     ErrorCard, ErrorMessage
│                         #   - Material shapes: MaterialShape draws one of
│                         #     utils/materialShapes.js's M3 Expressive shapes
│                         #     (decorative, aria-hidden). Each outcome has the
│                         #     app's shape (outcomeShape: approved sunny,
│                         #     refused cookie4, live cookie12, ceased gem), worn
│                         #     by StatusGlyph at the head of each merger card; event
│                         #     tiles are the cookie6 (shapeClipPath); the digest
│                         #     gives each section the app's shape; LoadingSpinner
│                         #     morphs through LOADING_SEQUENCE like the app's
│                         #     LoadingIndicator. Keep the mappings in step with
│                         #     the app's outcomeShape / DigestSection.shape()
│                         #   - Badges (all role="img", never role="status"):
│                         #     StatusBadge, WaiverBadge, NewBadge, AppealBadge,
│                         #     JudicialReviewBadge (its Federal Court twin, same
│                         #     indigo, balance-scale glyph), RefiledBadge. StatusBadge marks each decided
│                         #     outcome with a glyph (constants/outcomeIcons.js,
│                         #     shared with MergerOutcomeHeading) and has two
│                         #     forms (both in mergerStatus.js): a tint
│                         #     (STATUS_COLORS) that fills only for the rare
│                         #     adverse outcomes (EMPHATIC_OUTCOMES), and the
│                         #     `solid` form (SOLID_STATUS_COLORS) that fills
│                         #     every outcome, worn by the merger list
│                         #   - Card scaffolding reused across pages: CollapsibleCard,
│                         #     CardCollapseGrid, ShowMoreDivider, EmptyStateCard,
│                         #     StatCard, DetailStatGrid, MergerGridCard (a merger in a
│                         #     CardCollapseGrid — the dashboard's recent cards and the
│                         #     Phase 2 completed matters — as MergerCardFace on its
│                         #     tint, with a shorter meta line than the list's). Every
│                         #     clickable merger card moves with MERGER_CARD_MOTION
│                         #     (utils/classNames.js): corners spring to 40px on hover
│                         #   - Timelines: MergerTimeline, Phase2Timeline,
│                         #     UpcomingEventsTimeline, RecentEventsTimeline,
│                         #     BusinessDayProgress. The dashboard's upcoming and
│                         #     recent timelines both draw through EventDayTimeline
│                         #     (day rail, rows, same-type collapsing), so a change
│                         #     to either's look goes there. MergerTimeline is
│                         #     drawn as M3 Expressive's progress indicator: the
│                         #     active indicator, a gap, the secondary-container
│                         #     track with its stop dot, and today as the slider's
│                         #     handle. Flat, not the wavy variant. A Tribunal review
│                         #     (utils/tribunalReview.js) carries the line past the
│                         #     ACCC's determination, in the appeal indigo, to the
│                         #     day the Tribunal's decision is due, with an earlier decision
│                         #     or withdrawal marked along the way; not
│                         #     while a public benefit application is on foot
│                         #   - Outcome: MergerOutcomeHeading — the status line
│                         #     above every merger's title, stating the outcome
│                         #     once decided and the live status until then
│                         #     (utils/mergerOutcome.js getHeaderStatus, whose
│                         #     determination-over-status precedence mirrors
│                         #     StatusBadge). What merely qualifies that — "with
│                         #     conditions", a concluded appeal's result — is
│                         #     folded into its run of text, since those are
│                         #     part of what the outcome is. A live "under
│                         #     appeal" is not a qualifier but a second status
│                         #     the matter carries, so it is set in the same
│                         #     type and wears the gavel that is the appeal's
│                         #     own glyph everywhere it appears (AppealBadge
│                         #     too). A live Federal Court judicial review is
│                         #     another such status ("Under judicial review",
│                         #     balance scale), and washes the header indigo too. Nothing on the line is shrunk into a chip,
│                         #     and the detail page shows no separate status or
│                         #     appeal badge. MergerDetail fills the whole title block
│                         #     from constants/outcomeHeader.js, which has two
│                         #     registers: a decided matter takes a deep fill
│                         #     with white text and flips the links and
│                         #     TrackButton inside it to their on-dark treatment
│                         #     (`onDark: true`), a live one is white (pale
│                         #     tint of its status colour when suspended or
│                         #     referred) and keeps the light treatment.
│                         #     Only the deep fills wash out to indigo when a
│                         #     matter is under appeal. The merger list cannot
│                         #     borrow that fill — nine in ten matters are
│                         #     "Approved", so it would colour the whole page.
│                         #     Its cards follow the Android app's MergerCard
│                         #     instead (MergerCardFace, shared with the industry
│                         #     and party pages): tinted by outcome
│                         #     (constants/outcomeCard.js) in three steps —
│                         #     white while live, a light 10% green once
│                         #     approved, 18% for the rare outcomes — led by the
│                         #     outcome's shape and glyph (StatusGlyph) and its
│                         #     words in its colour, with the flag badges on the
│                         #     same line, then
│                         #     the name and one meta line (id, dates, business
│                         #     day). Two to a row from `lg`. StatusBadge and
│                         #     StatusGlyph resolve the outcome through the same
│                         #     utils/statusDisplay.js. /commentary wears the
│                         #     same card, with its notes on a white panel inside.
│                         #     An expanded industry on /industries wears it `compact`:
│                         #     smaller, the name on one line, no meta line.
│                         #   - Tracking/notifications: TrackButton, NotificationPanel,
│                         #     BellIcon
│                         #   - Global UI: CommandPalette, KeyboardShortcutsHelp,
│                         #     SearchInput, FeedbackPopup
│                         #   Charts live in Treemap.jsx,
│                         #   PhaseDurationComparison.jsx,
│                         #   TurnaroundTrendChart.jsx and
│                         #   DurationEcdfChart.jsx; all follow the
│                         #   canvas + sr-only data table pattern in docs/accessibility.md.
│                         #   DurationEcdfChart draws one "share concluded by
│                         #   day N" curve and is shared by Statistics (all-time,
│                         #   with its business/calendar-day toggle) and
│                         #   CurrentStatus (the selected 30/90-day window) —
│                         #   one component is what keeps the two readings
│                         #   comparable. The card, its <h2> and the statutory
│                         #   deadline to mark belong to the caller.
│                         #   TurnaroundTrendChart is memo()'d: CurrentStatus
│                         #   re-renders on the window toggle it doesn't depend
│                         #   on, and its only prop is the generated monthly
│                         #   block. It registers its own Chart.js scales rather
│                         #   than relying on the host page (as Statistics and
│                         #   Dashboard do for theirs), so it renders on any page.
│                         #   __tests__/ holds the vitest suites, incl. accessibility.test.jsx.
├── constants/            # Shared literal tables: navPages.js (single source of truth for
│                         #   the navbar, command palette and keyboard shortcuts — each
│                         #   entry declares which of those surfaces it appears on, and
│                         #   Navbar, CommandPalette, useKeyboardShortcuts and
│                         #   KeyboardShortcutsHelp all derive their lists from it rather
│                         #   than keeping copies. A shortcut-only page, on neither the
│                         #   navbar nor the palette, is fine. Array
│                         #   order is the shortcut help overlay's reading order; the
│                         #   other two surfaces sort by navOrder/paletteOrder.
│                         #   constants/__tests__/navPages.test.js pins the invariants:
│                         #   unique paths and chord keys, and every path a real route
│                         #   in routes.js),
│                         #   mergerStatus.js, appeal.js, judicialReview.js (mirrors
│                         #   scripts/constants/judicial_review.py), regime.js, cardStyles.js,
│                         #   chartColors.js, outcomeDotColors.js, outcomeHeader.js,
│                         #   outcomeIcons.js, statutoryDeadlines.js,
│                         #   headerButton.js (the Track/Share header pill variants),
│                         #   promo.js (the dashboard's promo banners, in priority order),
│                         #   recentEventTypes.js (label/icon/colour per recent-events.json
│                         #   type, and whether the dashboard's Recent events timeline shows it;
│                         #   key order is significance within a day),
│                         #   eventAccents.js (each colour family's tile, label and hover on
│                         #   both dashboard timelines: a row lights up in its event's colour)
├── context/              # TrackingContext.jsx — global merger + industry follow state via localStorage
│                         #   (industry follows flag only new filings/determinations). What a follow
│                         #   surfaces and each event's key are utils/trackedEvents.js, shared with
│                         #   the notification service worker. PushContext.jsx — optional browser
│                         #   notifications on top; following never depends on them. Asked once:
│                         #   the browser prompt on the next follow (push/followOffer.js, called
│                         #   from TrackingContext's follow actions), then PushToggle's "Enable
│                         #   browser notifications" button in the panel until its × is pressed
├── push/                 # Browser notifications over FCM, the same topics and "check now" message
│                         #   as the Android app (see docs/android-push.md#browsers): topics.js (names
│                         #   shared with scripts/push/fcm.py and the app), webPush.js (token, topic
│                         #   sync through the signup Worker; the Firebase SDK is loaded only once
│                         #   switched on), store.js (the IndexedDB copy of the follow state the
│                         #   worker reads), news.js (the worker's follow check) and sw.js (the
│                         #   service worker, built to /sw.js by vite.config.js: no fetch handler,
│                         #   no caching). Inert until FIREBASE_WEB_CONFIG and FIREBASE_VAPID_KEY in
│                         #   config.js are filled in
├── icons/                # Every icon, one module each (symbols/, brands/), re-exported by
│                         #   index.js. Rollup puts a whole module in one chunk, so an icon
│                         #   defined in index.js would ship in the initial bundle whichever
│                         #   page uses it (__tests__/icons.test.js). symbols/: Material
│                         #   Symbols Rounded (weight 400), inlined at build time by Vite's `?raw`
│                         #   import from svg/, which `npm run icons` copies out of the
│                         #   @material-symbols/svg-400 devDependency (the deploy build omits
│                         #   devDependencies; __tests__/svg.test.js fails if the copies drift);
│                         #   createIcon.jsx crops the viewBox to the 800-unit live area.
│                         #   Filled on a tonal tile or shape and for a selected state,
│                         #   outlined in buttons and menus. brands/: LinkedIn, Bluesky and
│                         #   GitHub, from Font Awesome Free
├── hooks/                # useDebounce.js, useFetchData.js, useKeyboardShortcuts.js,
│                         #   useDecodedParam.js, useTurnstile.js (the Cloudflare
│                         #   Turnstile widget lifecycle — script injection, explicit
│                         #   render, token, reset, teardown — shared by the digest
│                         #   signup and the feedback form), useBackgroundRefresh.js
│                         #   (mounted once from App.jsx; periodically re-fetches
│                         #   whatever data is currently on screen — on regaining tab
│                         #   visibility, plus a long fallback interval — via
│                         #   dataCache.revalidate, so an open tab picks up freshly
│                         #   published data without a full reload),
│                         #   useEntrance.js (useEntrance/useCountUp — entrance animations
│                         #   that play as an element scrolls into view, used by /merged's
│                         #   counting figures and growing bars. The *finished* state is the
│                         #   default: reduced motion, no IntersectionObserver, the
│                         #   prerender and jsdom all render the real figure and never a
│                         #   zero, and the ramp plays once per value)
├── theme/                # m3.js builds the Material 3 colour scheme from the brand green
│                         #   with Google's material-color-utilities (TonalSpot, 2025 spec;
│                         #   primary pinned to the brand) and the neutral-palette greys;
│                         #   `npm run theme` writes m3-theme.json, which tailwind.config.js
│                         #   reads. __tests__/m3Theme.test.js fails if the JSON drifts and
│                         #   holds the scheme's text/outline pairs to WCAG. The library is a
│                         #   devDependency only, never in the bundle
├── utils/                # chartSetup.js (the single Chart.js registration point — import it
│                         #   from any module that draws a chart; registering per page instead
│                         #   silently breaks a chart reused on a page that registered less,
│                         #   and jsdom cannot catch it, so utils/__tests__/chartSetup.test.js
│                         #   guards both halves. It also sets every chart's M3 look — Inter,
│                         #   on-surface-variant text, surface-container grid, M3's plain
│                         #   tooltip, rounded bars, gapped doughnut segments — so a chart's
│                         #   own options carry only what is particular to it),
│                         #   dates.js, dataCache.js, lastVisit.js,
│                         #   classNames.js, searchIndex.js,
│                         #   businessDayProgress.js, formatMedian.js, phase2Summary.js,
│                         #   industryGroups.js, slug.js, shard.js, preNotification.js, pageMeta.js,
│                         #   industryDivision.js (which industries/ file an ANZSIC code is in —
│                         #   mirrors scripts/industry_division.py) and industryNode.js (reads one
│                         #   node back out of that file; the only module that knows the packing),
│                         #   treemapTail.js, mergerOutcome.js, partyMembers.js, durationEcdf.js,
│                         #   eventOrder.js (the detail page's newest-first event list; a
│                         #   same-day notification always sorts as the oldest event),
│                         #   eventAnchor.js (the `#event-…` id each detail-page event row carries,
│                         #   which NotificationPanel links to; upcoming deadlines link to
│                         #   #assessment-timeline instead),
│                         #   mergerSort.js (the merger list's ?sort= vocabulary: the field table
│                         #   the select is built from and the comparator it drives),
│                         #   mergerFilters.js (the merger list's filters, one search param and
│                         #   one predicate each; each select's option counts are taken with every
│                         #   *other* filter applied. The date filter is ?from=/?to= (YYYY-MM-DD,
│                         #   either end open) on the notification date), dateTimeline.js (that filter's geometry: weekly bars,
│                         #   monthly past ~18 months, and the quick ranges. Drawn by
│                         #   components/DateRangeFilter.jsx, whose bars are a pointer-only drag
│                         #   shortcut; the quick ranges are the keyboard route),
│                         #   mergerList.js (the shared dataCache key for
│                         #   mergers/list.json), mergerListPosition.js (how far down the list the
│                         #   reader was, restored on Back or the detail page's "Back to all
│                         #   mergers" link, which carries RESTORE_LIST_POSITION_STATE),
│                         #   timelineAxis.js (the horizontal milestone track's geometry —
│                         #   percentAlong, clampedLabelStyle and the above/below-line
│                         #   offsets — shared by Phase2Timeline and the refiled cards;
│                         #   MergerTimeline keeps its own positioning code but the same
│                         #   conventions), timelineExtensions.js (where each extension sits
│                         #   on the detail timeline), mergerListView.js, quarterlyReport.js
│                         #   (reading helpers for quarterly.json), share.js (share-menu URLs),
│                         #   prefetch.js (a page's chunk and data fetched once the pointer or
│                         #   focus rests on a link: spread routePrefetch(path) on it. It calls
│                         #   routes.js's prefetchRoute, not preloadRoute, whose failed chunk
│                         #   reloads the tab (staleDeploy.js)),
│                         #   trackEvent.js (the anonymous feature-usage ping to the signup
│                         #   Worker's POST /event),
│                         #   mergerTransition.js (the fade from one merger page to another,
│                         #   on the browser's View Transitions API, for links drawn with
│                         #   components/MergerSwapLink; a plain navigation without it.
│                         #   The detail page's header and clock hold one height across
│                         #   matters so the swap doesn't jump)
├── prerender/            # renderStatic.jsx: pages rendered from their real components into the
│                         #   build-time prerendered HTML (frontend/buildWorker.js loads it through a
│                         #   throwaway Vite SSR server, since a plain Node module can't import
│                         #   JSX, on its own thread while the bundle builds; the service worker
│                         #   is built the same way). Only pages fully known at build time: /nick-twort, /privacy,
│                         #   /copyright, and /commentary from commentary.json. The hub pages
│                         #   (/mergers, /industries, /parties) get link-list bodies from their JSON
│                         #   in prerender.js instead. Also renderFooter (the real Footer, in every
│                         #   prerendered page's chrome), renderNavbars (StaticNavbar.jsx: the
│                         #   Navbar's markup from constants/navbar.js, one copy per highlighted
│                         #   destination, its three layouts chosen by breakpoint. The live
│                         #   Navbar takes its layout from the same widths
│                         #   (constants/navScreens.js, which tailwind.config.js makes the
│                         #   `nav-social`/`nav-full` screens), stepping down only if a layout
│                         #   doesn't fit, so the bar is the same before and after mount —
│                         #   change the two together)
│                         #   and renderHome (components/DashboardTop from stats.json, the top of
│                         #   the dashboard). The homepage can't be dist/index.html, which Pages also
│                         #   serves for every URL without a file of its own, so prerender.js writes
│                         #   it to /prerendered/home and `/  /prerendered/home  200` in
│                         #   public/_redirects serves it at /. If that rewrite breaks, / silently
│                         #   falls back to the bare shell: no canonical, JSON-LD or body
│                         #   (pageMeta.test.js pins the rule). Every prerendered head tag that
│                         #   <SEO> also writes is marked data-rh, so Helmet replaces rather than
│                         #   duplicates it on mount (prerender/__tests__/headTags.test.jsx)
└── data/                 # ACT public holidays JSON
                          #   (act-public-holidays.json — source of truth for both the Python
                          #   pipeline and the frontend; authoritative list published at
                          #   https://www.cmtedd.act.gov.au/communication/holidays. Substitute-day
                          #   rules: a weekend ANZAC Day moves to the following Monday; Christmas
                          #   Day/Boxing Day substitutes are moot since the statutory 23 Dec-10 Jan
                          #   shutdown already excludes that period. The pipeline and a frontend
                          #   vitest test both fail loudly if the calendar's horizon shrinks to
                          #   less than ~1 year ahead — extend this file when that happens.)

scripts/                  # A Python package — entry points run as `python -m scripts.…`
├── extract_mergers.py    # Parse HTML → merger data JSON
├── enrich_pdfs.py        # Run questionnaire/NOCC/Phase 2 Notice PDF parsing, auto-fix missing dates
├── questionnaire_probe.py # Guess a missing questionnaire's URL from recent filename shapes (HEAD
│                         #   probe); used by detect_missing_questionnaires, report-only
├── check_phase2_notice_ocr_needed.py # CI helper: does a pending Phase 2 Notice need OCR?
├── send_weekly_email.py  # Send weekly digest email via Cloudflare Worker
├── fix_missing_notification_dates.py # Suggest freezing missing notification dates (review PR
│                         #   from pipeline.yml; carries its earlier guess forward, see its docstring)
├── compress_pdfs.py      # Shrink oversized PDFs so Pages will serve them
├── document_versions.py  # Retire byte-identical "_N" re-uploads of a document: each re-bind
│                         #   in _merge_events records the old copy in the event's internal
│                         #   previous_versions (URL, title, date); extract_mergers then deletes
│                         #   it only if its bytes match the current file (a DOCX is compared as
│                         #   the original and takes its converted PDF with it). Differing copies
│                         #   are kept. The detail file publishes only retired_url_gh, which the
│                         #   PDF Pages Function 301s to the surviving copy. `python -m
│                         #   scripts.document_versions [--apply]` backfills leftovers on disk
├── check_deploy_assets.py # CI check: no deploy asset exceeds Cloudflare Pages' 25 MiB limit
├── check_deployment.py   # Asks a fresh deployment for the homepage, its data, the API and a PDF
│                         #   (deploy-site.yml, after each upload)
├── sync_pdfs_r2.py       # Mirror data/raw/matters' PDFs into the R2 bucket named by R2_PDF_BUCKET,
│                         #   before the pipeline's commit. Compares the two (MD5 = ETag), so a
│                         #   failed run is made good by the next; nothing without the variable
├── r2_binding.py         # Whether wrangler.toml binds the PDFS bucket: the one switch, which
│                         #   build.sh (its own grep), check_deploy_assets and the sync all follow.
│                         #   Stdlib only, for workflows that install nothing
├── check_watchlist.py    # CI check: has a watchlisted merger changed this run? (see docs/notifications.md)
├── unfreeze_mergers.py   # Unfreeze entries in data/frozen_events_mergers.json (whole merger or single events)
├── normalization.py      # Data cleaning utilities
├── date_utils.py         # Date parsing helpers
├── slug.py               # Human-readable URL slugs for merger detail pages
├── shard.py              # Which shard bucket a party record lives in (matches frontend/src/utils/shard.js)
├── industry_division.py  # Which industries/{division}.json file an ANZSIC code is packed into
│                         #   (matches frontend/src/utils/industryDivision.js)
├── cutoff.py             # Skip old mergers logic
├── merger_filters.py     # Canonical merger loading/filtering helpers (single source of truth)
├── paths.py              # REPO_ROOT / SCRIPTS_DIR anchors, so no module hardcodes its own depth
├── accc_http.py          # HTTP requests to accc.gov.au (curl_cffi, impersonating Chrome)
├── stage_determinations.py # Which phase each of a matter's determinations belongs to
│                         #   (see *Public benefit phase* below)
├── build.sh              # Site build (`bash scripts/build.sh`), run by Cloudflare Pages and
│                         #   deploy-site.yml alike: builds the frontend, then copies
│                         #   data/raw/matters PDFs into dist/ (unless R2 serves them)
├── scrape/
│   ├── scrape.py         # Scrape the ACCC register into data/raw/ (curl_cffi via
│                         #   accc_http, a session per thread, lxml, 24 threads), clean each page's
│                         #   per-request churn (clean_html_bytes, ported byte-for-byte
│                         #   from scrape.sh's perl) and drop the site chrome (trim_chrome:
│                         #   a denylist of skip links, header/megamenu, breadcrumb, footer,
│                         #   scripts, stylesheets and the subscribe modal; every <meta>,
│                         #   <link> and <title> and anything it doesn't name are kept, and a
│                         #   page whose chrome holds matter content is stored whole with a
│                         #   ::warning::). Every stored page is a fixed point of both.
│                         #   --clean-file PATH re-cleans one file (pipeline.yml, after
│                         #   a rebase); --clean-stored re-cleans every stored page without
│                         #   scraping (run it after changing either); --all ignores cutoff
│   ├── scrape_targets.py # Decide which matters need re-scraping
│   ├── expected_matters.py # Which matter IDs the triggering email named that the
│                         #   listing hasn't served (case numbers read off the cards);
│                         #   scrape.py re-crawls the listing until none are missing,
│                         #   since a new matter its unstable sort drops has no stored
│                         #   URL for scrape_targets to recover. Emailed matters are
│                         #   also scraped and extracted past cutoff (--include-ids on
│                         #   scrape_targets and extract_mergers), since the email says
│                         #   they changed
│   ├── scrape_summary.py # Human-readable summary of a scrape run for the Actions log
│   ├── scrape_tribunal.py # Scrape Australian Competition Tribunal matter pages (drives a
│                         #   real Chrome via nodriver; deps in requirements-tribunal.txt)
│                         #   Skips a concluded matter once its documents are mirrored and
│                         #   45 days have passed since concluded_date, and for as long as
│                         #   its full reasons are still to come (--include-concluded)
│   ├── comcourts_portal.py # Fetch + parse a Federal Court file on the Commonwealth Courts
│                         #   Portal (plain urllib; ported from nwbort/scrape-fed)
│   └── scrape_federal_court.py # Fill judicial_reviews.json's portal blocks; mirrors orders
│                         #   (plain HTTP) and judgments (scrape_tribunal's Chrome downloader)
│                         #   Skips a finalised file once everything on it is mirrored (name
│                         #   its merger_id or pass --include-concluded to re-scrape), and
│                         #   clicks through the portal's pre-maintenance notice page
├── parse/
│   ├── parse_determination.py   # Extract text from determination PDFs
│   ├── parse_questionnaire.py   # Process questionnaire documents. Parses are cached by PDF hash in
│                         #   questionnaire_data.json: bump _PARSER_VERSION with any change that
│                         #   can alter one, or it never reaches the PDFs already parsed
│                         #   (--check-stored, run by the tests, re-parses every stored PDF
│                         #   and fails if a bump is missing)
│   ├── parse_nocc.py     # Parse Notice of Competition Concerns summary PDFs
│   ├── parse_phase2_notice.py # Parse "decision to proceed to Phase 2" notice PDFs
│   └── determination_text.py # Clean PDF-extracted determination text for the CLI bundle
├── detect/
│   ├── detect_duplicates.py  # Identify duplicate merger entries (review PR from pipeline.yml)
│   ├── detect_related_mergers.py # Suggest waiver→notification pairs (review PR from pipeline.yml)
│   ├── detect_related_parties.py # Suggest same-entity party groups (review PR from pipeline.yml;
│   │                     #   an all-high-confidence batch is auto-merged with a verification issue)
│   ├── related_parties_batch.py # Batch LLM-assisted related-party suggestions
│   └── party_matching.py # Shared party normalisation + group matching
├── generate/
│   ├── generate_static_data.py  # Generate all frontend JSON files
│   ├── generate_similar_mergers.py # Suggest similar mergers by industry/party overlap
│   ├── generate_weekly_digest.py  # Generate digest.json for weekly summary
│   ├── generate_sitemap.py   # Generate sitemap.xml (runs in pipeline.yml beside the RSS feed)
│   ├── sitemap_lastmod.py    # Pinned lastmods for hand-edited pages (commentary, author,
│                         #   privacy, copyright) in sitemap_lastmod.json; bumped by the
│                         #   .githooks/pre-commit hook when a page's sources are committed.
│                         #   Enable with `git config core.hooksPath .githooks`
│   ├── generate_rss_feed.py  # Generate RSS feed
│   ├── quarterly_pdf.py  # The /quarterly report as a PDF per complete quarter
│                         #   (reportlab), into public/data/reports/, drawn from the
│                         #   committed quarterly.json by quarterly-report.yml — not
│                         #   by the pipeline, which dispatches it when that changes. Deterministic, so an unchanged
│                         #   quarter is not a diff
│   ├── data_manifest.py  # dist/data/manifest.json for the Android and iOS apps (run by build.sh, not committed)
│   ├── altstore_source.py # frontend/public/altstore.json, the AltStore Classic source for the iOS
│                         #   app, from nwbort/accc-mergers-app-ios's GitHub releases (each carries
│                         #   mergers-fyi.ipa and altstore-version.json, made by that repo's
│                         #   release.yml). Run by pipeline.yml every run; the IPAs stay on GitHub
│   ├── og_cards.py       # The generic link-preview cards (frontend/public/og/) and which one
│                         #   each merger page shows (detail files' og_card). Run by hand
│                         #   to redraw; a test fails if a card is missing
│   ├── site_icons.py     # The favicons, app icons and Apple touch icon in frontend/public/, drawn
│                         #   from the Android app's launcher mark (copied geometry; favicon.svg is
│                         #   the vector twin). Run by hand to redraw; a test fails if one is stale
│   ├── cli_bundle.py     # Build the accc-mergers-cli bundle (gitignored) from generate_static_data's
│                         #   in-memory records, bumping the tracked cli-manifest.json only when the
│                         #   bundle's bytes change (--cli-bundle update|force|republish). Also the
│                         #   only home of the NOCC summaries: the site never served them
│   ├── build_cli_sqlite.py   # Build cli.sqlite from the CLI bundle
│   └── static_data/      # Generator package used by generate_static_data.py (outputs/, loaders, enrichment)
├── atproto/              # ATmosphere publishing (see docs/atproto.md). client.py is a
│                         #   hand-rolled XRPC client over requests; records.py maps a
│                         #   generated merger detail file to a fyi.mergers.matter record;
│                         #   publish_lexicons.py / publish_matters.py / post_bluesky.py are
│                         #   the entry points, each a no-op without ATPROTO_APP_PASSWORD.
│                         #   State lives in data/processed/atproto_{records,posts}.json
├── push/                 # fcm.py: Android, iOS and browser push over Firebase Cloud Messaging topics, from
│                         #   the live manifest.json's changes (see docs/android-push.md).
│                         #   Topic names shared with the app's notify/Push.kt and frontend/src/push/topics.js
├── linkedin/             # LinkedIn posting (see docs/linkedin.md), reusing
│                         #   atproto/post_bluesky.py's milestones/state helpers: webhook.py
│                         #   sends one JSON POST per milestone to a Make.com scenario that
│                         #   posts to the page, share_links.py is the manual fallback (ntfy
│                         #   push of a prefilled composer link), text.py the post's wording
│                         #   (incl. little-format escaping). State in
│                         #   data/processed/linkedin_posts.json
├── constants/            # Shared Python literals (merger_status.py, site.py, tribunal.py,
│                         #   judicial_review.py,
│                         #   regime.py — mirrors frontend/src/constants/regime.js; keep in step)
├── tools/                # Interactive admin web UIs (resolver, commentary, advisors, related_parties)
└── tests/                # Pytest suite covering the pipeline, generators, and CI checks

data/
├── raw/                  # Scraped HTML files and PDFs
├── processed/            # Intermediate JSON (mergers.json, commentary.json, advisors.json.enc)
│                         #   advisors data is backend-only: never published to the frontend, and
│                         #   stored encrypted as advisors.json.enc (cleartext advisors.json is
│                         #   gitignored). See scripts/tools/README.md (ADVISORS_PASSPHRASE).
│                         #   tribunal_appeals.json is a hand-maintained overlay of Australian
│                         #   Competition Tribunal appeals, keyed by merger_id, merged in at
│                         #   generate_static_data time (loaders.load_tribunal_appeals +
│                         #   enrichment.link_tribunal_appeals). Each value is a *list*, one
│                         #   record per tribunal matter, since each applicant can lodge its
│                         #   own (MN-65005: ACT 3 by IAG, ACT 4 by RACWA). The merger gets
│                         #   `appeals` (one entry per matter: the detail page's cards, the
│                         #   ATProto record) and `appeal`, a merger-level summary that keeps
│                         #   the old single-record shape for everything else (badges, digest,
│                         #   email, dashboard, hearing date): under appeal while any matter is
│                         #   current, appellants and numbers joined. See
│                         #   enrichment.summarise_appeals. It sets the merger's under_appeal
│                         #   flag and folds every matter's documents into the event
│                         #   timeline, without touching the ACCC-scraped status/determination.
│                         #   Each record's documents[] list is filled in automatically from its
│                         #   own tribunal matter page by scripts/scrape/scrape_tribunal.py (the daily
│                         #   scrape-tribunal.yml workflow, which drives a real Chrome via
│                         #   nodriver to clear Cloudflare); the other fields are hand-maintained.
│                         #   That scrape is additive: the tribunal prunes its own filings table
│                         #   (superseded documentary indexes, say), and a document it removes is
│                         #   kept in documents[] — still mirrored, still a timeline event — and
│                         #   reported on the run. Delete one by hand to drop it for good.
│                         #   The tribunal's own decisions link to a page wrapping a Federal
│                         #   Court judgment, not a file; the scrape follows those to the
│                         #   judgment's Word document on fedcourt.gov.au and mirrors the DOCX
│                         #   (converted to PDF by pipeline.yml like any other).
│                         #   faq.json is the hand-written questions shown at /faq:
│                         #   {questions: [{id, question, answer: [markdown, …]}]}.
│                         #   The id is the page's anchor (/faq#follow-a-merger), so
│                         #   outputs/faq.py fails the build on a duplicate or
│                         #   malformed one. Edit and push; the pipeline regenerates.
│                         #   party_descriptions.json is a hand-written paragraph about
│                         #   each major party's business, keyed by party id
│                         #   ({descriptions: {coles: "…"}}, plain text), published as
│                         #   `description` in the party's shard record and shown on its
│                         #   page above the automated summary. An id matching no party
│                         #   (say, after grouping two) only warns. Edit and push; the
│                         #   pipeline regenerates. A party on DESCRIPTION_THRESHOLD (6)
│                         #   or more matters without one gets a
│                         #   `missing-party-description` issue, closed once it is added.
│                         #   quarterly_commentary.json is hand-written commentary
│                         #   for the quarterly report, keyed by quarter as the page
│                         #   URL names it (26Q3): a list of markdown points, each
│                         #   shown in "The quarter in brief" on /quarterly and in
│                         #   the PDF. Edit and push; the pipeline regenerates.
│                         #   quarterly_versions.json is each quarter's report
│                         #   version history (v1, v1.1, v2, … and the date each
│                         #   appeared), bumped by generate_static_data whenever
│                         #   that quarter's block in quarterly.json changes
│                         #   (minor when only the histograms moved)
│                         #   (static_data/quarterly_versions.py) and committed
│                         #   by the pipeline.
│                         #   judicial_reviews.json is the Federal Court twin of
│                         #   tribunal_appeals.json, keyed by merger_id, a list of one record
│                         #   per Federal Court file, merged in at generate_static_data time
│                         #   (loaders.load_judicial_reviews + enrichment.link_judicial_reviews).
│                         #   Hand-maintained apart from each record's `portal` block, which
│                         #   scripts/scrape/scrape_federal_court.py fills in from the
│                         #   Commonwealth Courts Portal (in scrape-tribunal.yml, after the
│                         #   tribunal scrape): file details, and per application its listings
│                         #   (orders and judgments mirrored under data/raw/matters/), documents
│                         #   filed (merged additively, like the tribunal's) and parties with
│                         #   contact details (kept, never published). Unlike a tribunal appeal
│                         #   the lifecycle is read off the portal (constants/judicial_review.py):
│                         #   concluded once the court finalises the file, the outcome from the
│                         #   "Finalised - ..." listing; hand status/outcome override. The merger
│                         #   gets `judicial_reviews` (one per file: the detail page's card),
│                         #   a `judicial_review` summary in the old single-record shape, and
│                         #   `under_judicial_review` while any file is current, which reads
│                         #   "Under judicial review" on the header line and washes it indigo as
│                         #   an appeal does. Every document filed, order, judgment and past court
│                         #   listing becomes a timeline event (`is_appeal`, `review_forum:
│                         #   'federal_court'`, so it collapses with tribunal runs; a listing that
│                         #   made orders or gave judgment is told by those, carrying its outcome
│                         #   as `court_outcome`); future hearings (not chambers or administrative
│                         #   listings) are upcoming events. No judge is published.
├── README.md             # Layout + provenance of everything under data/
├── known_notification_dates.json # Manually-confirmed/frozen notification dates
├── frozen_events_mergers.json # Mergers whose event timeline is pinned against re-scrape
│   processed/phase1_estimates.json # Frozen filing-time phase-1 duration estimates,
│                         #   keyed by merger_id. Written by generate_static_data.py
│                         #   (static_data/phase1_estimate.py) and committed by the
│                         #   pipeline. Each merger's estimate is computed once and
│                         #   frozen, so it stays an at-filing snapshot. The pool is the
│                         #   completed phase-1 reviews whose questionnaire asked a
│                         #   similar number of questions (buckets ≤3 / 4-5 / 6-9 / 10+,
│                         #   ≥8 peers, else the whole-of-market median); question count
│                         #   is the strongest filing-time signal available, since the
│                         #   ACCC publishes the questionnaire a median of 1 business day
│                         #   after notification. Pooling on ANZSIC industry (method
│                         #   version 1) scored worse than a plain global median and was
│                         #   dropped — see the module docstring for the backtest.
│                         #   Forward-chained: a merger's pool holds only reviews that had
│                         #   already concluded when it was filed (recorded as as_of), so
│                         #   a method migration recomputes history without hindsight. The
│                         #   earliest matters have too little history and get no estimate
│                         #   (invisible on the site — the forecast renders only while a
│                         #   matter is open). A matter whose question_count no longer matches
│                         #   the questionnaire it was filed with (published late, or its
│                         #   parse corrected) is recomputed, still forward-chained to the
│                         #   same as_of. The count is never a remedy, Phase 2 or public
│                         #   benefit questionnaire's (filing_question_count). Attached to each notification merger as
│                         #   phase_1_estimate (see mergers/{id}.json). Backend-only.
│   processed/atproto_records.json # Digest of each fyi.mergers.matter record as last
│                         #   published, so a run rewrites only what moved. Written by
│                         #   scripts/atproto/publish_matters.py; an optimisation, not a
│                         #   source of truth (the publish is an upsert). Its sibling
│                         #   atproto_posts.json is the set of milestones already posted
│                         #   to Bluesky. Both only exist once publishing is configured
├── digest-archive/       # Past weekly digest.json snapshots, plus sent.json: each production
│                         #   send, so the next digest covers everything since the last one
│                         #   emailed (the first after the summer shutdown reaches back over it)
└── output/               # Not deployed. Full enriched mergers.json (offline analysis;
    │                     #   gitignored, written by every local generate_static_data run)
    └── cli/              # Bundled data files for accc-mergers-cli (only cli-manifest.json tracked)
```

## Common Commands

```bash
# Frontend development
cd frontend
npm install
npm run dev       # Vite dev server at localhost:5173
npm run build     # Production build to dist/
npm run lint      # ESLint
npm run preview   # Preview production build
npm test          # Vitest suite (~1030 tests); npm run test:watch to iterate
npm run theme     # Regenerate src/theme/m3-theme.json (the M3 colour scheme)
npm run icons     # Copy the SVGs src/icons uses out of @material-symbols/svg-400

# Data pipeline (from repo root)
pip install -r scripts/requirements.txt
python -m scripts.scrape.scrape
python -m scripts.extract_mergers
python -m scripts.generate.generate_static_data

# ATmosphere publishing (from repo root; every entry point has --dry-run,
# which needs no credentials)
python -m scripts.atproto.publish_lexicons --dry-run
python -m scripts.atproto.publish_matters --dry-run
python -m scripts.atproto.post_bluesky --dry-run
python -m scripts.atproto.publish_standard_site --dry-run
python -m scripts.linkedin.webhook --dry-run   # LinkedIn via Make.com; see docs/linkedin.md

# Tests
python -m pytest scripts/tests/
cd workers/<worker-name> && npm test   # per-Worker suite, where one exists

# Cloudflare Workers (same scripts in every workers/* directory, except that
# mergers-digest-signup has no `tail` — use `npx wrangler tail` there)
cd workers/<worker-name>   # dir name == deployed Worker name
npm install
npm run dev          # local wrangler dev server
npm run deploy:dry   # build without uploading
npm run deploy       # production deploy
npm run tail         # stream live logs
```

## Code Conventions

- **React**: Function components with hooks. PascalCase for components, camelCase for functions/utilities.
- **State**: React Context (TrackingContext) for global tracking. localStorage for persistence. URL search params for filter state. Module-level in-memory cache (dataCache.js) to prevent refetch flicker.
- **Styling**: Utility-first Tailwind, in Material 3 Expressive, after the Android app. Colours are M3 roles from `src/theme/m3-theme.json` (`primary` `#335145`, `primary-container`, `secondary-container`, `surface-container-*`, `outline`, `error`, …); Tailwind's `gray` is the scheme's neutral palette, so `text-gray-*` stays on-theme. The neutrals (surfaces, greys, outlines, and `secondary`, the fill of every tonal control) are a cool grey of `m3.js`'s own, not TonalSpot's green ones: green is kept for the brand and for approvals, so it still means something. An outcome is an M3 custom colour with its own roles (`approved`, `refused`, `ceased`, `suspended`, and the flags `appeal` and `refiled`: the colour with `on-*` ink, and `*-container` with `on-*-container`; the referral's yellow is `referral-fixed-dim` with `on-referral-fixed`), and each dashboard event kind a container pair named after its hue (`blue-container`, `on-blue-container`, …), all built in `src/theme/m3.js` from the colours the app uses — harmonised toward the brand green except where that would move a colour toward the neighbour it is told apart from. `approved` is pinned to emerald-700 (`PINNED`), as `primary` is to the brand, since at tone 40 it reads as the brand green. Badges, card fills, the detail header and event tiles use these, not Tailwind's hue scales; hover on a filled surface is M3's state layer (the ink at 8%), and error text is `text-error`. A mix of fixed colours (a tint over white, a state layer) is written out as its hex with the recipe, naming the role, in a comment beside it, never as `color-mix()`, which older browsers drop with the whole background; `constants/__tests__/precomputedTints.test.js` checks each against its recipe and the theme. Cards are white (`CARD` in `utils/classNames.js`, 24px corners, `shadow-card`: a hairline and a soft shadow) on the `surface-container-low` page, which `m3.js` pins to the pre-redesign slate-50 (`PAGE`), under the old faint green washes (`.gradient-mesh`); white on it is too close in tone to stand apart unaided. The navbar is white on a hairline at rest; menus and dialogs are surface containers at `shadow-elevated`. A figure inside a card (a median, a count) sits on a tonal `STAT_TILE`, not between hairline dividers; a card's title is `CARD_TITLE` with no rule beneath it. Shapes follow the Expressive scale (`rounded-md` 8 → `rounded-3xl` 32); buttons are pills (`BUTTON_FILLED`/`BUTTON_TONAL`) with `press-morph`, which squares them off on press; option rows are connected button groups (`SegmentedToggle`). Motion: the default easing is M3's emphasized curve, `ease-spring` overshoots for things that grow or change shape. Headlines use `type-emphasized`. Mobile-first responsive design with sm/md/lg breakpoints. No scoped CSS — all Tailwind utility classes.
- **Material 3 on `/merged`**: the Australia Merged deck predates the site-wide
  theme and still uses its `m3-*` names (colours, shape scale, the two easings).
  They are aliases of the same generated scheme in `tailwind.config.js`,
  except that its surfaces and containers are TonalSpot's own green ones (the
  theme's `deck` block), where the site's are neutral; new code uses the
  unprefixed roles. Its outcome tile is `MergedGlyph`, distinct
  from the generic `MaterialShape`. A Material shape marks an *outcome* or a
  section; don't spend it as decoration on a card that isn't about one.
- **Icons**: Material Symbols Rounded from `src/icons`, never Font Awesome (its brand marks aside).
- **Python**: Type hints in function signatures. Docstrings for modules and functions. ProcessPoolExecutor for concurrent extraction in extract_mergers.py.
- **ESLint**: Flat config (eslint.config.js). Unused vars ignore pattern `^[A-Z_]`.
- **Accessibility**: WCAG 2.2 AA. The colour families (`phase-1`, `phase-2`, `tribunal-appeal`, `waiver`, `cleared`, …; `families` in `src/theme/m3-theme.json`, built by `src/theme/m3.js` as one tonal palette each: DEFAULT tone 40, `dark` 30, `light` 80, `pale` 90) keep text on the `dark` shade, which `m3Theme.test.js` holds to 4.5:1 on white and on `pale`; badges are `role="img"`, never `role="status"`; charts pair a presentational canvas with a labelled wrapper and an `sr-only` data table; every route has an `h1`. See `docs/accessibility.md` for the conventions and how to re-run the axe audit.
- **Node version**: 26.13.0 (pinned in both `frontend/.nvmrc` and the root `.node-version`; must be a version Cloudflare Pages' node-build already has a definition for, which lags nodejs.org by a few days)
- **Commit messages**: describe the change only — no Claude/AI attribution. `.claude/settings.json` turns the default trailers off (`attribution.commit`/`pr` empty, `sessionUrl` false) and a `PreToolUse` hook (`.claude/hooks/check_commit_message.py`) denies any `git commit` whose message carries a `Co-Authored-By: Claude` trailer, a "Generated with Claude Code" line, or a claude.ai session link. Mentioning Claude Code in a message is fine; claiming it as the author is not.

## Key Data Flow

1. `pipeline.yml` scrapes the ACCC website → raw HTML in `data/raw/`
2. It extracts new/changed matters → `data/processed/mergers.json`
3. `generate_static_data.py` produces frontend JSON files in `frontend/public/data/`
4. The site deploys. With `PAGES_DEPLOY_FROM_ACTIONS` set, `deploy-site.yml`
   does it: a workflow that pushes deployed files to `main` must dispatch it,
   since a `GITHUB_TOKEN` push triggers nothing (`test_deploy_site.py` checks).
   Without it, Cloudflare Pages auto-deploys on push to main — but only for pushes
   matching the dashboard's **build watch paths**, which name top-level
   directories and are not set from this repo. Renaming one silently stops
   deploys; see [`docs/deployment.md`](docs/deployment.md#dashboard-settings).

### Consultation section: two ACCC page formats

From Aug 2026 the ACCC began rewriting each matter page's **Consultation**
section, page by page as each matter is next edited (MN-40039 was among the
first published with it). `extract_mergers.py` handles both formats and will
need to until the rollout finishes:

- **Old**: a prose blurb (`field_acccgov_consultation_text`) stating the
  response deadline, plus a table of consultation documents using the same
  markup as "Decisions and key events" — so `_scrape_events` picked the
  questionnaire up as an ordinary attachment row.
- **New**: a structured consultation paragraph with its own header,
  description, status, open/closing dates and a questionnaire file reference
  (now served from `/system/files/moderated_files/`). The document table is
  gone, so `_scrape_consultation_events` reads the questionnaire out of that
  section and rebuilds the same timeline event, and the deadline comes from the
  "Closing date" field rather than from prose.

Two consequences worth knowing:

- Events for questionnaires read out of the new section carry
  `is_questionnaire_event: true`, because the consultation header the ACCC uses
  as the title does not always contain the word "questionnaire" (MN-45024's is
  "OEConnection-Epyx - Phase 1 consultation"). Anything that classifies an
  event as a questionnaire checks the flag first and the title second.
- When a page switches format the questionnaire is re-uploaded under a new URL
  and is sometimes re-titled and re-dated, so `_merge_events` re-binds these
  events by normalised attachment filename (`_same_consultation_document`)
  rather than the usual title+date rule.

The ACCC also now deletes the whole Consultation section once a consultation
closes, where it previously left a "the period … has concluded" blurb behind —
`consultation_response_due_date` still falls back to the stored value.

### When a Tribunal decision is due

`tribunal.decision_due_date` (`scripts/constants/tribunal.py`) works out the
last day the Tribunal has to decide, from s 100P of the Act: 90 calendar days
from the later of 14 days after the ACCC's reasons were published and the day
the applicant gave its concise statement (assumed to be the last day allowed,
30 days after filing, unless `concise_statement_date` is recorded). Extensions
are hand-entered: when the Tribunal's directions extend the period ("Extended
review period", usually in the first directions), set `extension_days` on the
matter's record in `tribunal_appeals.json` to the total: 60 (s 100P(3), once),
90 (s 100P(5), once) or 150. It is `null` while a public benefit application is
on foot, which stops the clock. Published as `decision_due_date` on `appeals[]`
and `appeal`. The assessment timeline ends on it, a review decided or withdrawn
earlier being marked partway along (`utils/tribunalReview.js`). While live it
is a `tribunal_decision_due` upcoming event: on the dashboard inside the usual
60 days, in "Coming up" and follow alerts at any distance.

**An appeal withdrawn** is hand-entered too: `status: "concluded"`,
`outcome: "withdrawn"`, `concluded_date` (the day it was withdrawn) and
`effective_determination` (the ACCC's own, which stands). The timeline marks
the withdrawal where it happened, "Appeal
withdrawn by …" joins the event list (so followers are alerted), and the
hearing and deadline stop being upcoming events. With several matters each is
withdrawn on its own, and the review stays live until all are concluded.

### Recording a Tribunal decision

The Tribunal's decision is hand-entered; the hourly tribunal scrape mirrors its
orders and reasons but never sets the outcome. In the matter's record in
`data/processed/tribunal_appeals.json` set `status: "concluded"`, `outcome`
(`affirmed` / `set_aside` / `varied`; the Tribunal cannot remit),
`effective_determination` (what now stands: `"Not approved"` when a refusal is
affirmed, `"Approved"` when one is set aside) and `concluded_date` (the day it
was handed down), plus `effective_has_conditions` only if the Tribunal settled
conditions itself. Push to `main`. From that one edit:

- the pipeline regenerates the site: the header and badges read "… · confirmed
  on appeal" / "… · on appeal" / "… · varied on appeal", the matter drops out
  of "under appeal", and its link card becomes the decision's
  (`og_cards.CARDS`, drawn from `post_bluesky.TRIBUNAL_DECISION_HEADLINES`);
- `post-milestones.yml` posts it to Bluesky and LinkedIn as a
  `tribunal-decided` milestone (`--dry-run` shows the wording first);
- the next digest leads with it: its own first section on /digest, the email's
  subject, lede and a "Refusal upheld" / "Cleared on appeal" chip, and the
  LinkedIn digest post's headline (`send_weekly_email.tribunal_decisions`);
- the detail page links the decision from the appeal card, a "Tribunal
  determination" header pill and the At a glance row, once a Tribunal-issued
  decision dated on or after `concluded_date` is in `documents[]`: the summary
  until the full reasons are listed, then those
  (`getTribunalDecisionDocUrl` in `utils/mergerOutcome.js`).

`/merged` only shows it if the deck is not frozen at an earlier date
(`FREEZE_AFTER` in `outputs/merged.py`): its long-war card ends with the
decision only when that is on or before the deck's `as_at`. For Coles –
Kalgoorlie (MN-01068) the dashboard banner is written ahead too: swap
`KALGOORLIE_TRIBUNAL_PROMO` in `DASHBOARD_PROMOS` (`constants/promo.js`) for
`KALGOORLIE_DECISION_PROMOS.<outcome>`.

### Public benefit phase

After a Phase 2 determination that refuses a merger or clears it on
conditions, the parties have 21 calendar days to apply for a public benefit
determination. The register's stage then becomes **"Public benefit phase"**
(lower-case "benefit", unlike the phase labels — match stages with
`merger_status.stage_phase()` / `isPublicBenefitStage()`, never a bare `in`).
The phase runs 50 business days: public benefit assessment by BD 20, the
parties' responses or remedy offer by BD 35. MN-65005 was the first matter
expected to reach it.

- **Per-phase determinations.** The register has one headline determination,
  so once the stage moves on it can't say which phase a determination belongs
  to. `scripts/stage_determinations.py` records each phase's determination as
  it is seen and carries it forward in `mergers.json` (`stage_determinations`,
  stored only when it differs from what the headline says). Enrichment reads
  `phase_*_determination` and `public_benefits_determination` from it, and
  extraction uses it to keep the Phase 2 determination event's title and flag.
- **The matter is live again.** While the application runs
  (`public_benefit_in_progress`), enrichment clears the headline determination
  and reads the status as under assessment, as for a matter still in Phase 2.
  The Phase 2 outcome stays in `phase_2_determination`, and the matter stays on
  the Phase 2 tracker and in every Phase 2 count (`enrichment.reached_phase_2`,
  not the stage).
- **Timetable.** A leftover Phase 2 deadline is replaced with BD 50 from the
  application (or dropped until one appears); `public_benefit_assessment_date`
  and `public_benefit_response_date` feed upcoming events and follow alerts.

## Static Data Files

All data files are pre-generated by `generate_static_data.py` (and other scripts).

Every generated directory below (`mergers/`, `parties/`, `industries/`,
`questionnaires/`) is **self-pruning**: each generator
deletes files it no longer writes (`scripts/generate/static_data/prune.py`), so a page
that stops being generated stops being served. This is what drops a trailing
paginated page when a list shrinks, and (in `parties/`) what removes a shard
bucket once nothing hashes into it. A generator that wrote nothing prunes
nothing, so a failed or empty load can never empty a directory.

The 20,000-file cap is guarded by `check-deploy-assets.yml`, which counts the
deployment on every push to `main` — including the prerendered HTML, derived
from the data files rather than measured, since it doesn't exist until build
time and is over half the total. Going over doesn't degrade gracefully: Pages
refuses the whole upload and keeps serving the previous deployment, so the
site stays up but silently stops updating, with every workflow still green.

### Party and industry files are packed, not one-per-item

Two directories hold many records per file, for the same reason: Cloudflare
Pages caps a deployment at 20,000 **files** (not bytes), so a one-kilobyte
file costs as much of that budget as a large one.

#### Parties are sharded

Party records are packed into a fixed set of 256 `shard-{nn}.json` buckets
keyed by party id: one file per party would spend a file of that budget on
each of thousands of one-kilobyte records.

The bucket is *computed* from the id, never looked up, so a party page is
still a single request. That makes the hash load-bearing across languages,
exactly like `slugify()`: `scripts/shard.py` writes the buckets and
`frontend/src/utils/shard.js` decides which one to fetch, and if they ever
disagree the SPA asks for the wrong bucket and *every* party page 404s.
`fixtures/shard-cases.json` pins the pair (both test suites read it), and
`prerender.js` re-checks every record's bucket against the JS function at
build time and **fails the build** on a mismatch — the whole real dataset as
a cross-language check, not just the fixture. FNV-1a is used because
Python's `hash()` is salted per process and JS has no built-in; it is not a
security primitive.

Changing `SHARD_COUNT` rehomes every party, invalidates every cached bucket
and rewrites the whole directory in one commit. It works (the generator
prunes the old names), but make it a deliberate choice.

#### Industry nodes are packed by ANZSIC division

`industries/` held one file per ANZSIC node — 825 of them, for every division,
subdivision, group and class. They are now packed one file per **division**:
`industries/F.json` carries every node under Wholesale Trade. That is 19 files
plus `_orphans.json` instead of 825, and 2.2 MB down to 0.7 MB (0.54 MB → 0.09
MB gzipped), because the bytes were mostly duplication: a merger tagged at a
class had its whole summary written four times over, into the class, its group,
its subdivision and its division, since every node lists the mergers rolled up
from its subtree. Inside one file each summary is stored once and referenced by
id.

Each file is `{division, nodes, mergers}`. A node entry holds its name, level,
parent code, child codes, stat counts, duration blocks (omitted when the node
has no completed reviews of that kind) and an ordered list of merger **ids** —
the order is load-bearing, since the summaries carry no sort keys. Breadcrumb
ancestors and each child's merger count are *not* stored: both are derivable
from the other nodes in the same file, and `frontend/src/utils/industryNode.js`
rebuilds them, handing the rest of the app the same node shape the per-node
files used to have. Nothing else knows about the packing.

The division is the right seam because every node has exactly one division
ancestor, and because `IndustryDetail` needs the *parent* node's durations for
its comparison chart — the parent is always in the same file, so the page went
from two fetches to one. Several followed industries under one division now
share a single fetch too.

Which file a code lives in is *computed*, never looked up, so an industry page
is still a single request — but unlike the party shard, the rule isn't derived
from the id: `45` sits under `H` only because of how ANZSIC numbers its
subdivisions. `scripts/industry_division.py` holds the 19-row range table and
`frontend/src/utils/industryDivision.js` mirrors it, making it load-bearing
across languages exactly like `slugify()` and the party shard hash: if they
disagree the SPA asks for the wrong file and every industry page 404s.
`fixtures/industry-division-cases.json` pins the pair (both suites read it),
the Python suite additionally checks the table against the real ANZSIC tree
(the fixture only proves the two copies agree with *each other*), and
`prerender.js` re-checks every node's file against the JS function at build
time and **fails the build** on a mismatch.

Placement follows that one rule for *every* code, including codes the ACCC has
mistyped: `5400` isn't a real ANZSIC node but its division is still derivable,
so it is filed under `J` — the frontend has nothing else to go on. Only a code
the table can't place at all (an unused subdivision number, a slashed tag) goes
to `_orphans.json`, which is written even when empty so the fallback always
exists rather than 404ing into the SPA's `index.html`.

| File | Description |
|------|-------------|
| `mergers/{id}.json` | Individual merger detail files. A notification with a pre-notification estimate carries both the raw `pre_notification` block and `pre_notification_summary` (`{kind, start_date, confidence}`, the reading the detail page shows and the API publishes; see `static_data/prenotification.py`). `same_party_mergers` lists the other matters between the same acquirer and target that aren't a refile (successive funding rounds, several assets from one seller), oldest filing first: worked out at generation time from shared acquirer *and* target party pages, or an identical merger name, by `static_data/same_parties.py`, with hand additions, exclusions and labels ("Series F") in `data/processed/same_party_mergers.json`. Not yet shown by the frontend |
| `api/v1/mergers.json` | The API, served as `/data/api/v1/mergers` (`outputs/api.py`, served by `functions/data/api/[[path]].js`, key-gated when `API_REQUIRE_KEY` says so): `list.json`'s entries plus `pre_notification: {kind, start_date, confidence}` (or `null`), under a `{version, updated_at, licence, attribution}` header. Most recently updated first (the site's "Last updated" order: `latest_event_date`, then `page_modified_datetime` within a day — `api.recency_key`), one merger per line. `updated_at` is when the content last changed, not when the generator ran: a content hash and its first-seen time are kept in `data/processed/api_updated.json` (committed by the pipeline), so an unchanged run is still a byte-identical file. See [`docs/api.md`](docs/api.md) |
| `mergers/list.json` | Lightweight list of every merger, one per line so a pipeline commit diffs per matter. One file, not pages: the /mergers page searches, filters and sorts the whole list in the browser, and it is ~110 KB gzipped. Shared with the command palette under one `dataCache` key (`utils/mergerList.js`) |
| `manifest.json` | Written by `scripts/build.sh` at deploy time (`scripts/generate/data_manifest.py`), never committed: a 12-hex-digit SHA-256 of each `mergers/{id}.json` and `industries/{division}.json`, plus the current Phase 2 ids. The Android and iOS apps' background check reads this one file (a 304 when nothing changed) instead of every followed merger, followed industry's file and `list.json`, and recomputes the hash from its cached copy, so the hash rule is shared with both repos (`nwbort/accc-mergers-app`, `nwbort/accc-mergers-app-ios`). `android-push.yml` diffs it between deploys to push to the apps. One file of the 20,000 |
| `/altstore.json` | Not data: the iOS app's AltStore Classic source, committed in `frontend/public/` by `pipeline.yml` (`scripts/generate/altstore_source.py`) from the iOS repo's releases, newest build first. `downloadURL` points at each release's IPA on GitHub. Each entry and the app's `appPermissions` come from the release's own `altstore-version.json`, read off the built app, since AltStore refuses an install whose entitlements differ from the source's. Not written until a release exists |
| `/.well-known/assetlinks.json` | Not data: committed in `frontend/public/.well-known/`. Digital Asset Links for the Android app, so mergers.fyi links open in it without asking: the Google Play copy (`fyi.mergers.app`) under Play's app signing key's SHA-256, and the sideloaded dev copy (`fyi.mergers.app.dev`) and debug builds under the app's own (upload) key. A new signing key needs adding here before the APK it signs ships; `scripts/tests/test_assetlinks.py` pins it |
| `/.well-known/apple-app-site-association` | Not data: committed in `frontend/public/.well-known/`, its iOS twin. Lets the iOS app (`nwbort/accc-mergers-app-ios`) open the same pages the Android app claims (`/`, `/mergers`, `/mergers/…`, `/industries…`, `/parties/…`, `/digest`; PDFs excluded), served as JSON by `_headers`. Its `appIDs` stays empty until the app has an Apple team (`{team id}.fyi.mergers.app`), the paid Apple Developer Program; until then it matches no app. `scripts/tests/test_app_site_association.py` pins which paths open in the app |
| `stats.json` | Aggregated statistics (counts, averages, medians) |
| `industries.json` | ANZSIC codes (as tagged on mergers) with merger counts, plus `broader`: the divisions, subdivisions and groups above them, counted over their whole subtree (a level that only repeats a narrower one's name and mergers is left out). `/mergers` offers both above its results when a search or the industry filter names one (`components/IndustryMatches`, matched by `utils/industrySearch.js`), each with a Track button |
| `industries/{division}.json` | One file per ANZSIC division, holding every node in its subtree (division/subdivision/group/class) — see *Industry nodes are packed by ANZSIC division* above. Each node carries hierarchy metadata (name, level, parent, children), stat counts, durations and an ordered list of merger ids; the summaries sit once per file in a `mergers` map (each carries `notification_date`/`determination_date` to drive industry-follow notifications). Generated for the full ANZSIC tree from `scripts/generate/static_data/anzsic_codes.json`. Codes outside that tree are filed by the same rule, falling to `_orphans.json` only when no division can be derived |
| `parties.json` | Every party (canonical group or single entity) with merger counts |
| `parties/shard-{nn}.json` | Mergers per party, grouped by role, packed into 256 buckets by party id — see *Party files are sharded* above |
| `upcoming-events.json` | Future consultation/determination dates |
| `recent-events.json` | Every register event dated in the last 14 days (Sydney), newest first, each tagged with a `type` by `outputs/recent_events.classify()` (title + event flags). Publishes every type; which ones the dashboard's "Recent events" timeline shows is the `shown` flag per type in `frontend/src/constants/recentEventTypes.js` |
| `commentary.json` | Mergers with user commentary |
| `faq.json` | The questions shown at `/faq`, hand-written in `data/processed/faq.json` and passed through by `outputs/faq.py`, which fails the build on a duplicate or unusable `id` (they are the page's anchors) or on an empty file. Each item is `{id, question, answer}`, the answer a list of markdown paragraphs |
| `digest.json` | Weekly digest of merger activity (from `generate_weekly_digest.py`) |
| `analysis.json` | Pre-computed analysis data. `current_status` (powering `/current-status`) re-cuts the same durations over rolling windows of recently *decided* matters (30/90 days), plus a per-decision-month series aligned index-for-index with `open_caseload`, so the filing-time question ("what is the ACCC turning around *now*") doesn't have to be answered from the all-time median. Each window's `notifications`/`waivers` block carries its own flat `duration_histogram` (business days → matters decided in exactly that many), the recent-window twin of the all-time histograms below, so the same ECDF can be drawn over just what was decided lately. Each window also carries `notifications_filed` and a `pre_notification` block (keyed by *filing* date, since that stage ends at filing rather than at a decision; the estimate is a calendar-day figure but is published here in business days, like every other duration on the page). Each window also carries `phase_1_speed` (the shape of `stats.json`'s `phase_duration.percentiles`) and `determinations` (`phase_1`/`phase_2`/`waivers` outcome counts for matters decided in the window), feeding the same cards as the dashboard. No waiver inflow is published, since a waiver only reaches the register once decided. `phase1_duration`/`waiver_duration` each carry a `duration_histogram`: a nested count map, business days → calendar days → number of completed reviews with that exact pair. Read business days by summing each inner map; read calendar days by folding the inner keys together (`frontend/src/utils/durationEcdf.js`) |
| `merged.json` | Australia Merged, the `/merged` year in review (`outputs/merged.py`). One `cards` array holding every card of the deck — its figures *and* its wording — plus `facts` (every figure, computed once), the `quiz` answers, `as_at`, and `complete`/`coverage` saying whether the year has actually finished. The copy is built from `facts`, so a sentence cannot contradict the data behind it and the page has no arithmetic in it; rewriting a card means editing a string in the copy block of that module. A card's `lede` opens it and renders before the body, its `coda` closes it and renders after — a punchline ("Almost.") is a `coda` or it lands before the thing it is punching. Every matter the copy names in prose is a markdown link to its page (`_link`), except a quiz option, where a link would give the game away; `SHORT_NAMES` gives a handful of matters the name the deck says out loud, checked against the register at generation time. Scope is split on purpose: counting cards (how many matters, how fast, what share cleared) are scoped to matters *filed* in the year, narrative cards (refusals, appeals, records) to what *happened* in it — Coles – Kalgoorlie was notified in the 2025 voluntary window and is the central matter of 2026. `YEAR` is one constant; a 2027 edition changes that line |
| `quarterly.json` | One block per calendar quarter since Q1 2026 (`outputs/quarterly.py`). Decisions are bucketed by decision date, notification inflow by filing date; waivers have no inflow (they reach the register only once decided). Each block: notification and waiver counts and outcomes, clearance rates, timing (median/average/p90 and a bucketed histogram, labels in `duration_buckets`), top ANZSIC divisions and the dated post-phase-1 `milestones` (each with the `label` the page and PDF show; a phase 2 outcome is labelled as the outcome itself, and a concluded Tribunal or Federal Court review as how it ended, e.g. "Federal Court review discontinued"). Each block's `pre_notification` is the estimated business days the quarter's notifications spent before filing (keyed by filing date, measured as `current_status` measures it; bucket labels in `pre_notification_buckets`). Each block's `appeals` lists the Tribunal matters live at some point in the quarter, with counts lodged / concluded / open at quarter end and a one-line `note` per matter shared by the page and the PDF. Only complete quarters are published: the quarter in progress appears once it has ended. `url_key` is the short `26Q3` form the page's path uses (`/quarterly/26Q3`); `report_pdf` is the quarter's PDF filename. `commentary` is hand-written points from `data/processed/quarterly_commentary.json` (keyed `26Q3`, each `{commentary, author?, date?}`, markdown), shown in the brief after the generated `findings` on the page and in the PDF. Each block's `findings` are the page's "in brief" sentences, written here so the page and the PDF agree. `version`/`version_date` say which edition of the quarter's report this is: a major version (`3`) when anything else in the block changes, a minor one (`3.1`) when only its histograms moved (history in `data/processed/quarterly_versions.json`), shown as `v3 · 2 Nov 2026` in the PDF's band and beside the page's date range; `first_published` is the date of its v1, the page's JSON-LD `datePublished` (`version_date` being its `dateModified`) |
| `reports/mergers-fyi-quarterly-merger-report-{YYYY}Q{n}.pdf` | The quarterly report as a PDF, one per quarter in `quarterly.json`, drawn from `quarterly.json` by `scripts/generate/quarterly_pdf.py` in `quarterly-report.yml` (not `generate_static_data`). Redrawn whenever `quarterly.json` or the drawing code changes, byte-for-byte deterministic; self-pruning |
| `referral-probability-by-day.json` | Modelled odds of a Phase 2 referral for a live Phase 1 matter (`static_data/referral_model.py`): `probabilities`, the curve by elapsed business day for a reference matter (questionnaire under `many_questions_min` questions, no extension), plus log-odds `adjustments` for a long at-filing questionnaire (`phase_1_estimate.question_count`, never `questionnaire_data`, which holds the latest — often Phase 2 — questionnaire), an unknown count, and a non-remedy timeline extension. Fitted jointly as a discrete-time logistic, every open matter-day weighted alike. `frontend/src/utils/referralOdds.js` applies it for the detail page's press-and-hold reveal; `python -m scripts.generate.static_data.referral_model` prints the fit and a cross-validated backtest |
| `serial-acquirers.json` | Serial-acquirer ("creeping acquisitions") detection |
| `theories_of_harm.json` | Keyword-classified theory-of-harm taxonomy |
| `phase2.json` | Current + completed Phase 2 matters with statutory milestones |
| `refiled-notifications.json` | Waivers declined then re-filed as notifications, split into current/completed, plus `not_refiled`: declined waivers with no re-filed notification (yet) |
| `extensions.json` | Phase 1 timeline extensions parsed from register notices (day counts, reasons, per-matter clock totals, Phase 2 correlation). Not read by the frontend |
| `questionnaires/{id}.json` | Lazy-loaded questionnaire files |

## GitHub Actions Workflows

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `pipeline.yml` | Push to `main`, weekdays 4×/day + Sunday once (Sydney time), `repository_dispatch` (email-triggered), manual | End-to-end scrape → extract → convert DOCX → enrich → generate static files (incl. `feed.xml` and `sitemap.xml`) → publish to the ATmosphere → commit; publishes `cli.sqlite`, opens tracking issues when needed (including one per notification with no questionnaire document, `missing-questionnaire`, with an ntfy push; a closed issue is never reopened, which is how a confidential matter is marked as expected; likewise one per decided waiver with no determination document, or whose linked determination failed to download, `missing-waiver-determination`, and its notification twin `missing-determination`; and one per stored page it can't parse, `unparsed-page`, or one for the lot past five), then runs all four detectors. The ATmosphere steps are `continue-on-error` and skip without their credentials — an unreachable PDS must not cost the run its scrape |
| `post-milestones.yml` | `workflow_run` after `pipeline.yml` completes on `main`, or dispatched by a pipeline run `GITHUB_TOKEN` started (which gets no `workflow_run`: the run after an auto-merge, a conflict retry, `/revert`, the tribunal scrape), manual | Hold the arrival of any new matter suggested as a refile (`refile_hold.py`, up to `REFILE_HOLD_SECONDS`, watching `main` for the review PR's merge), post new milestones to Bluesky (`post_bluesky.py`), then hand each new milestone to the Make.com webhook (`webhook.py`, `LINKEDIN_WEBHOOK_URL`), or failing that send its LinkedIn share link over ntfy, once Cloudflare Pages serves the matter's data as pushed (`share_links.py --wait-for-deploy`; LinkedIn caches the first scrape for a week), then commit `linkedin_posts.json`, `atproto_posts.json` and `refile_holds.json` with `[skip ci]`. A workflow of its own so the waits don't hold the pipeline's concurrency group. Inert without `LINKEDIN_WEBHOOK_URL`, or `LINKEDIN_SHARE_LINKS` and `NTFY_TOPIC` |
| `quarterly-report.yml` | Dispatched by `pipeline.yml` when its commit changes `quarterly.json`, push to `main` touching `quarterly.json`, `quarterly_pdf.py`, `og_cards.py`, `card_image.py`, `scripts/requirements.txt` or the workflow, manual | Draw the quarterly report PDFs, and each quarter's link card (`frontend/public/og/quarterly/`), from the committed `quarterly.json` (`python -m scripts.generate.quarterly_pdf`) and commit them if they changed. Its own workflow so typesetting stays out of the pipeline's run and concurrency group. Commits *without* `[skip ci]`, since the PDFs are deployed; the `GITHUB_TOKEN` push doesn't retrigger the pipeline |
| `android-push.yml` | `workflow_run` after `pipeline.yml` or `scrape-tribunal.yml` completes on `main` (dispatched instead by a pipeline run `GITHUB_TOKEN` started, as for `post-milestones.yml`), every 3 hours, manual | Push to the Android app, the iOS app (a silent APNs push, the message's `apns` block) and browsers that switched notifications on, over Firebase Cloud Messaging topics (`scripts/push/fcm.py`): once Pages serves the checkout's data, compare the live `manifest.json` with the one last seen (kept in the Actions cache, never committed) and message `merger-{id}` / `industry-{stem}` / `list` for each change, or one `all` message past 100. A message only says "check now"; the app's own check decides what's news. Inert without `FCM_SERVICE_ACCOUNT`. See [`docs/android-push.md`](docs/android-push.md) |
| `publish-cli-sqlite.yml` | Manual | Republish `cli.sqlite` + manifest to the orphan `cli-dist` branch. Regenerates from a fresh checkout (`generate_static_data --cli-bundle republish`), since nothing the bundle is built from is committed as such; publishes at the version main records and warns, rather than fails, if a later-day regeneration differs |
| `publish-lexicons.yml` | Push to `main` touching `atproto/lexicons/**` or the workflow itself, manual (with a `dry_run` input) | Publish the `fyi.mergers.*` schemas as `com.atproto.lexicon.schema` records. Its own workflow rather than a pipeline step: a lexicon changes only when a person edits one, so a path-filtered push fires exactly then, where `pipeline.yml` would re-read both records several times a day to learn nothing moved. A missing `ATPROTO_APP_PASSWORD` skips a push run and fails a manual one |
| `scrape-tribunal.yml` | Hourly at :23 from 8am-7pm Sydney time, weekdays only (`23 8-19 * * 1-5` with `timezone: Australia/Sydney`), manual | Scrape Australian Competition Tribunal matter pages into `tribunal_appeals.json`, then Federal Court files from the Commonwealth Courts Portal into `judicial_reviews.json`, and commit. Drives a real Chrome via nodriver (headful under Xvfb) to get past the tribunal site's Cloudflare challenge (and the Federal Court judgments site's), so it runs in CI; the portal itself is plain HTTP. Deps: `scripts/requirements-tribunal.txt` |
| `weekly-digest.yml` | Weekly (Sunday, Sydney time), manual | Generate `digest.json`: the latest week, or since the last digest sent (`data/digest-archive/sent.json`) when weeks went unsent |
| `send-weekly-email.yml` | Manual (schedule currently disabled) | Send the weekly digest email via the Cloudflare Worker, log a production send in `data/digest-archive/sent.json` on `main`, then, on a production send only, post it to LinkedIn through the Make.com webhook (`scripts/linkedin/digest.py`) |
| `test.yml` | Pull requests touching `scripts/**`, `atproto/**`, `fixtures/*.json`, `wrangler.toml` or `.github/workflows/**`, manual | Run the Python test suite |
| `frontend-test.yml` | Pull requests touching `frontend/**`, `functions/**`, `fixtures/*.json` or `scripts/build.sh`, manual | Run the frontend test suite, and build the site from `dependencies` alone, as the deploy does |
| `check-deploy-assets.yml` | Push touching `data/raw/matters/**`, `frontend/public/**` or the check itself, manual | Guards both Cloudflare Pages limits that fail silently: opens a tracking issue for any asset over the 25 MiB per-file limit, and for the deployment approaching the 20,000-**file** cap (reports at 80%, fails the run once over). See `scripts/check_deploy_assets.py` |
| `revert-auto-merge.yml` | `/revert` comment on an open `needs-verification` issue (owner/member/collaborator only) | Undo an auto-merged related-parties batch: move its groups into `related_parties.json`'s `rejected` list (so the detector never re-suggests them), push to `main`, dispatch `pipeline.yml`, close the issue. See `.github/actions/auto-merge-detection` |
| `deploy-site.yml` | Push to `main` touching deployed files (the build watch paths) or what the deploy itself runs on, dispatched by `pipeline.yml`, `quarterly-report.yml` and `weekly-digest.yml` after their own pushes, manual (`preview` or `production`) | Build the site and `wrangler pages deploy` it to the `mergers-fyi` project, then check the deployment works (`scripts/check_deployment.py`); a failed production deploy sends an ntfy push. Production runs are inert unless the repository variable `PAGES_DEPLOY_FROM_ACTIONS` is `true`; `preview` always works. One at a time, always deploying `main` as it stands. See [`docs/deployment.md`](docs/deployment.md#who-deploys-the-site) |
| `sync-pdfs.yml` | Manual | Fill or repair the R2 bucket of PDFs (`scripts/sync_pdfs_r2.py`), which `pipeline.yml` keeps in step from then on. In the pipeline's concurrency group. See [`docs/deployment.md`](docs/deployment.md#pdfs-in-r2) |
| `deploy-workers.yml` | Push to `main` touching `workers/accc-register-watcher/**`, `workers/mergers-digest-signup/**` or the workflow, manual (pick one Worker or both) | `npm test` then `wrangler deploy` for each changed Worker (both when the workflow changes). Needs `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`; without them a push skips, a manual run fails. See [`workers/README.md`](workers/README.md#deploying-from-github) |
| `workers-test.yml` | Pull requests touching `workers/**`, manual | For each directory under `workers/`: `npm ci`, `npm test --if-present`, `npm run deploy:dry` to bundle the Worker and validate its `wrangler.toml`, then `workers/check-starts.sh` to start it with `wrangler dev --local` and check it answers any HTTP status. Discovers Workers by glob, so a new one is covered automatically |

There is no standalone workflow for any detector, or for the sitemap. All four
detectors and `generate_sitemap.py` run inside `pipeline.yml`: a detector's
inputs only ever change when the pipeline changes them, so a cron on a fresh
checkout would only be guessing when that happened — and a separate sitemap
commit to `main` would re-trigger the whole pipeline for no new data. Re-run
any of it by dispatching `pipeline.yml`.

That note is about *crons*, not about standalone workflows as such, which is
why `publish-lexicons.yml` is one. Its input is a person editing a schema in
`atproto/lexicons/`, so a path-filtered push knows exactly when it changed
rather than guessing — and the pipeline, running several times a day, would
re-read two records that move perhaps once a year.

### Composite actions (`.github/actions/`)

- `detection-pr/` — one detector's whole lifecycle: branch off the base sha,
  run it, force-push its well-known fix branch and open/refresh/auto-close the
  review PR. Used by all four detectors in `pipeline.yml`. It also recovers the
  previous run's copy of the detector's data file from the fix branch and
  exposes it as `$PREVIOUS_DATA_FILE`, because the branch is rebuilt from
  `main` every run: `fix_missing_notification_dates.py` needs it (its default
  is *today*, so re-deriving would re-date every unreviewed candidate and
  discard corrections made on the branch), the other three ignore it.
- `auto-merge-detection/` — merge a detection PR whose suggestions are all
  high confidence (the detector's `--meta-json` says `all_certain`), open a
  `needs-verification` issue from its `--issue-markdown`, and push a priority-4
  notification. Used after the related-mergers and related-parties detectors,
  after which `pipeline.yml` dispatches a fresh run of itself (the merge is a
  `GITHUB_TOKEN` push, which starts no workflow), so the merge reaches the site
  without waiting for the next scheduled run;
  with `revertable` the issue also offers `/revert` (`revert-auto-merge.yml`),
  which only makes sense for a detector that keeps a rejection list
  (`related_parties.json`'s `rejected`), or the next run merges it straight back.
- `ntfy/` — publish a push notification to an [ntfy](https://ntfy.sh) topic.
- `tracking-issues/` — the missing-document issue lifecycle shared by the
  `missing-questionnaire`, `missing-waiver-determination` and
  `missing-determination` checks: one issue
  per matter a detector lists, an ntfy push for new ones, auto-close once the
  document appears, and never re-create an issue that exists in any state. The
  detectors write its input through `_write_tracking_issues` /
  `_tracking_issue` in `extract_mergers.py`; another check is another call to
  each, not another copy. `missing-party-description` uses it too, keyed by
  party id, from the file `generate_static_data` writes
  (`outputs/parties.missing_descriptions`). So does `unparsed-page`
  (`extract_mergers.report_unparsed_pages`), with `reopen-comment` set: a page
  can break again after it is fixed, so an issue closed as completed reopens,
  and closing one *as not planned* is how to dismiss it.

### Push notifications

The workflows that open something for review push an ntfy notification to a
phone, so a candidate related-merger or related-party PR isn't lost in the
GitHub email stream. Configured entirely by a `NTFY_TOPIC` repo secret; without
it every notification is skipped and nothing else changes. `detection-pr`
fingerprints the suggested lines and stores the hash in the PR body so a
re-detection of the same unmerged candidates doesn't re-notify on every
pipeline run. See [`docs/notifications.md`](docs/notifications.md).
