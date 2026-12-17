/**
 * Shared Tailwind class strings used across multiple components.
 */

/** Prose styles for rendered markdown content (ReactMarkdown wrappers). */
export const PROSE_MARKDOWN = "text-gray-600 prose prose-sm max-w-none leading-relaxed [&>p]:mb-4 [&>ul]:mb-4 [&>ul]:list-disc [&>ul]:pl-5 [&>ul>li]:mb-2 [&>ol]:mb-4 [&>ol]:list-decimal [&>ol]:pl-5 [&>ol>li]:mb-2 [&_a]:underline";

/**
 * Base card container: a Material 3 card. White (surface-container-lowest) on
 * the slate page, with the Expressive scale's 24px corners and the resting
 * `shadow-card` (a hairline and a soft shadow), since white on that page is
 * too close in tone to stand apart by itself. prerender.js keeps a copy.
 */
export const CARD = "bg-white rounded-2xl shadow-card";

/**
 * How a merger card (MergerCardFace on its outcome's tint: /mergers, the
 * dashboard, industry and party pages, similar mergers) answers the pointer.
 * On hover its 24px corners spring out to 40px, a change you see at a glance
 * on a card this size, and it lifts; pressed, it squares off (press-morph) and
 * squishes a little, as the Android app's card does. press-morph carries the
 * transition, so the card must not set its own transition-property.
 */
export const MERGER_CARD_MOTION =
  "press-morph shadow-card hover:rounded-[2.5rem] hover:shadow-card-hover active:scale-[0.97]";

/**
 * Title of a content card on a detail page ("Acquirers", "Phase 1 duration",
 * "Sub-industries"): M3's title-medium. Darker and heavier than
 * SECTION_HEADING, which labels the fields and groups inside a card, so the
 * two don't read as one level.
 */
export const CARD_TITLE = "text-base font-semibold text-gray-900 tracking-tight";

/** Muted label heading: M3's label-medium. */
export const SECTION_HEADING = "text-xs font-semibold text-gray-600 tracking-wide";

/**
 * Buttons, as M3 Expressive's common buttons: full pills that square off a
 * little when pressed (`press-morph`). Filled for the main action, tonal for
 * a secondary one, text for the least.
 */
export const BUTTON_FILLED = "press-morph inline-flex items-center justify-center gap-2 rounded-full bg-primary text-white px-5 py-2.5 text-sm font-semibold hover:bg-primary-dark hover:shadow-card-hover disabled:opacity-50 disabled:cursor-not-allowed";
export const BUTTON_TONAL = "press-morph inline-flex items-center justify-center gap-2 rounded-full bg-secondary-container text-on-secondary-container px-5 py-2.5 text-sm font-semibold hover:shadow-card-hover disabled:opacity-50 disabled:cursor-not-allowed";

/**
 * A card on the merger detail page that points somewhere else: the matter a
 * notification is paired with, an appeal's application, a Federal Court file.
 * A tonal amber surface (the waiver/referral amber at 22% over white), no
 * border or shadow, led by a SectionIcon in the solid amber. The whole card is
 * the link, so it lifts to level 2 on hover. gray-600 secondary text keeps
 * well over 4.5:1 on the tint. Full class strings so Tailwind keeps them.
 */
export const CALLOUT_CARD = "flex items-center gap-4 rounded-2xl px-6 py-4 mb-6 bg-[#fef0ce]";  // referral-fixed-dim #f9bd22 at 22% over white
export const CALLOUT_CARD_LINK = `${CALLOUT_CARD} transition-shadow hover:shadow-card-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-primary`;

/**
 * A figure inside a card (a median, a count): a tonal tile on the white card,
 * told apart from its neighbours by tone and a gap rather than by the hairline
 * dividers the pages used before the Material 3 redesign. The tone is
 * surface-container, a neutral grey a step below the page's: a tile in the
 * page's own colour read as a hole cut through the card. On it secondary text
 * is gray-600, and a better/worse figure takes the approved/refused roles
 * (4.7:1 and 5.5:1), not the cleared/declined `dark` shades. Bring your own
 * padding.
 */
export const STAT_TILE = "rounded-xl bg-surface-container";

/**
 * A text input or textarea: M3's filled field, in the tone of the merger
 * list's filters, its top corners rounded. The fill alone is too faint to find
 * the field by (about 1.2:1 on a white card), so, as in M3, an active
 * indicator runs along the bottom edge in `outline`, which clears 3:1 against
 * the fill, its hover tone and the card (WCAG 1.4.11); it turns primary on
 * focus. Bring your own width and any `resize-none`.
 */
export const TEXT_FIELD = "rounded-t-lg border-b border-outline bg-surface-container-high px-4 py-3 text-sm text-gray-900 placeholder-gray-500 hover:bg-surface-container-highest focus:outline-none focus:border-primary focus-visible:ring-2 focus-visible:ring-primary transition-colors disabled:opacity-50";
