import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { FaLinkedin, FaBluesky } from 'react-icons/fa6';
import { HEADER_BUTTON_BASE, HEADER_BUTTON_VARIANTS } from '../constants/headerButton';
import { CheckIcon, LinkIcon, MailIcon, ShareIcon } from '../icons';
import { prefersNativeShare, shareTargets, shareUrl } from '../utils/share';

const TARGET_ICONS = {
  linkedin: FaLinkedin,
  bluesky: FaBluesky,
  email: MailIcon,
};

const MENU_WIDTH = 256; // w-64

const ITEM_CLASS =
  'flex w-full items-center gap-2.5 px-3 py-2.5 text-sm font-medium text-gray-700 rounded-xl hover:bg-gray-900/[0.08] hover:text-gray-900 focus:outline-none focus-visible:bg-gray-900/[0.08] focus-visible:ring-2 focus-visible:ring-primary';

/**
 * "Share" pill that sits beside TrackButton in a page header.
 *
 * On a phone it opens the device's share sheet. Everywhere else it opens a
 * small menu: copy the link, or share it to LinkedIn, Bluesky or email.
 *
 * The menu is portalled to <body> because the headers it sits in clip their
 * overflow (the detail pages' `.card-accent` cards do), which would cut a
 * dropdown off at the card's edge. Focus moves into the menu when it opens and
 * back to the button when it closes, so the portal doesn't strand keyboard
 * users at the end of the document.
 *
 * @param {string} path  Site path to share; made absolute against SITE_URL.
 * @param {string} title What the link is — the post text / email subject.
 * @param {'light'|'dark'|'tint'} [tone] Which header surface the pill sits on
 *   (constants/headerButton.js). Overrides `onDark`.
 * @param {string} [label] The button's own text and accessible name.
 *   Defaults to "Share", named "Share this page" for a screen reader.
 * @param {string} [className] Replaces the header-pill classes outright, for
 *   a page whose buttons aren't header pills (/merged's deck). The caller
 *   then owns the focus ring and the open state's look.
 * @param {{text: string, label: string, done: string}} [copy] What the menu's
 *   copy item puts on the clipboard and what it reads. Defaults to the link.
 *   Pass this when the link alone isn't the thing being shared — /merged
 *   copies the reader's score, which ends with the URL anyway. The field
 *   below the item stays the link: it is the by-hand fallback for when the
 *   clipboard is unreachable, and a single line can't hold more than one.
 * @param {boolean} [copyOnOpen] Copy as the button is pressed, rather than
 *   waiting for the menu item. For a page where copying is what most readers
 *   came for, so the press does it and the menu becomes the other options
 *   rather than a gate in front of the common one. The item still works, and
 *   still shows the copied state, which is where the confirmation comes from.
 * @param {(method: string) => void} [onShare] Told how the reader shared,
 *   once it has happened: 'copy' (once per opening, however many times the
 *   item is pressed), 'native' (the share sheet completed, not dismissed),
 *   or a menu target's id ('linkedin', 'bluesky', 'email'). For a page that
 *   counts its shares; the button behaves the same without it.
 */
function ShareButton({ path, title, onDark = false, tone, label, className, copy, copyOnOpen = false, onShare }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [position, setPosition] = useState(null);
  const buttonRef = useRef(null);
  const menuRef = useRef(null);
  const menuId = useId();
  const variant = HEADER_BUTTON_VARIANTS[tone ?? (onDark ? 'dark' : 'light')];
  const url = shareUrl(path);
  const copyItem = copy || { text: url, label: 'Copy link', done: 'Link copied' };
  // The visible text has to appear in the accessible name (WCAG 2.5.3), so a
  // caller that renames the button names it outright. Only the bare "Share"
  // of a page header gets "this page" added — it needs the context, and a
  // label that is already a sentence does not.
  const accessibleName = label || 'Share this page';

  const close = useCallback((restoreFocus = true) => {
    setOpen(false);
    setCopied(false);
    setPosition(null);
    if (restoreFocus) buttonRef.current?.focus();
  }, []);

  // Anchor the menu under the button's right edge, in document coordinates so
  // it scrolls with the page; clamped so it never runs off the left edge.
  const place = useCallback(() => {
    const rect = buttonRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPosition({
      top: rect.bottom + window.scrollY + 8,
      left: Math.max(8, rect.right + window.scrollX - MENU_WIDTH),
    });
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    window.addEventListener('resize', place);
    return () => window.removeEventListener('resize', place);
  }, [open, place]);

  const shown = open && position !== null;

  useEffect(() => {
    if (shown) menuRef.current?.querySelector('button, a')?.focus();
  }, [shown]);

  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (e) => {
      if (menuRef.current?.contains(e.target) || buttonRef.current?.contains(e.target)) return;
      close(false);
    };
    const onKeyDown = (e) => {
      if (e.key === 'Escape') close();
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, close]);

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(copyItem.text);
      if (!copied) onShare?.('copy');
      setCopied(true);
    } catch {
      // No clipboard access (insecure context, permission denied): select
      // the visible link instead so the reader can copy it by hand.
      const field = menuRef.current?.querySelector('input');
      field?.focus();
      field?.select();
    }
  };

  const handleClick = async () => {
    if (open) {
      close();
      return;
    }
    // Before anything else, and without waiting on it: a refused clipboard
    // must not keep the menu or the share sheet from opening.
    if (copyOnOpen) copyLink();
    if (prefersNativeShare()) {
      try {
        // `text` as well as `title`, because most targets build the post
        // from text + url and ignore the title: without it a phone reader
        // shares a bare link. On /merged that text is their score, which is
        // the whole point of the card, and the URL is appended separately so
        // it isn't said twice.
        await navigator.share({ title, text: title, url });
        onShare?.('native');
        return;
      } catch (err) {
        // The reader dismissed the sheet: that is an answer, not a failure.
        if (err?.name === 'AbortError') return;
        // Anything else (no user activation, a blocked target) falls through
        // to the menu so there is still a way to get the link.
      }
    }
    place();
    setOpen(true);
  };

  // Leaving the menu by Tab closes it; the next element in the page's own
  // order is the reader's to choose, so focus is not pulled back.
  const handleBlur = (e) => {
    const next = e.relatedTarget;
    // Moving to the Share button itself is left to its click, which toggles
    // the menu shut; closing here too would have that click reopen it.
    if (menuRef.current?.contains(next) || buttonRef.current?.contains(next)) return;
    close(false);
  };

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        onClick={handleClick}
        className={
          className ||
          `${HEADER_BUTTON_BASE} ${open ? variant.active : variant.inactive} ${variant.focus || ''}`
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={accessibleName}
      >
        <ShareIcon className="w-3.5 h-3.5" aria-hidden="true" />
        {label || 'Share'}
      </button>
      {shown && createPortal(
        <div
          ref={menuRef}
          id={menuId}
          role="dialog"
          aria-label="Share this page"
          onBlur={handleBlur}
          className="absolute z-50 w-64 p-2 bg-surface-container rounded-2xl shadow-elevated animate-pop-in origin-top"
          style={{ top: position.top, left: position.left }}
        >
          <button type="button" onClick={copyLink} className={ITEM_CLASS}>
            {copied
              ? <CheckIcon className="w-4 h-4 text-emerald-600" aria-hidden="true" />
              : <LinkIcon className="w-4 h-4 text-gray-500" aria-hidden="true" />}
            {copied ? copyItem.done : copyItem.label}
          </button>
          <input
            type="text"
            readOnly
            value={url}
            aria-label="Link to this page"
            onFocus={(e) => e.target.select()}
            className="mt-1 mb-2 w-full h-8 px-3 text-xs text-gray-600 bg-surface-container-highest rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          />
          <div>
            {shareTargets({ url, title }).map(({ id, label, href }) => {
              const Icon = TARGET_ICONS[id];
              const external = !href.startsWith('mailto:');
              return (
                <a
                  key={id}
                  href={href}
                  className={ITEM_CLASS}
                  onClick={() => {
                    onShare?.(id);
                    close(false);
                  }}
                  {...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}
                >
                  <Icon className="w-4 h-4 text-gray-500" aria-hidden="true" />
                  {label}
                  {external && <span className="sr-only"> (opens in a new tab)</span>}
                </a>
              );
            })}
          </div>
          <p className="sr-only" aria-live="polite">
            {copied ? `${copyItem.done} to clipboard` : ''}
          </p>
        </div>,
        document.body,
      )}
    </>
  );
}

export default ShareButton;
