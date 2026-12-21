"""Render the link card image for one Bluesky post.

A post's card is what people see in a feed, and the site's one shared Open
Graph image says the same thing under every post. This draws a card that says
what the post is about instead: the milestone's headline, the matter's name
and the register's own identifier, on the colour the site gives that outcome
(see ``frontend/src/constants/outcomeHeader.js``), so a clearance reads green
and a refusal red in a feed the same way they do on the matter page.

Nothing here is written to disk. The PNG is built in memory, uploaded as a
blob and referenced from the post record; the PDS keeps it for as long as the
post exists, and the repository and the Pages deployment never see it - which
matters, because Pages counts files, not bytes.

Rendering is best-effort by design. With no usable font (a bare runner) or any
drawing error, ``render_card`` returns ``None`` and the caller falls back to
the shared image: a post is worth more than its picture.
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

#: Bluesky crops a card thumbnail to roughly 1.91:1; this is the Open Graph
#: size the site's own image uses.
WIDTH, HEIGHT = 1200, 630

#: The site's generic cards are drawn at twice that (2400x1260). LinkedIn
#: re-encodes what it scrapes and a 1x card came back soft; the extra pixels
#: survive that. Same aspect ratio, so every crop is unchanged. The per-post
#: cards stay at 1x on Bluesky: they are uploaded as blobs, and Bluesky caps
#: those at 1 MB. LinkedIn's per-post cards (``scripts/linkedin/webhook.py``)
#: are drawn at this scale, for the same re-encoding.
STATUS_CARD_SCALE = 2

#: Card fills, keyed by tone. The hexes are the Tailwind 700 shades the site
#: uses for the same outcomes; each clears 4.5:1 against white text.
TONES = {
    "cleared": "#047857",  # emerald-700
    "refused": "#b91c1c",  # red-700
    "ceased": "#7e22ce",  # purple-700
    "phase-2": "#b45309",  # amber-700
    "contested": "#4338ca",  # indigo-700
    "live": "#335145",  # the site's primary
    "on-hold": "#4b5563",  # gray-600, the materially incomplete badge
    "refiled": "#b45309",  # amber-700, the Refiled badge
}

#: Phase 2's amber, light enough to show on the outcome fills: the rule on a
#: card for an outcome reached in Phase 2 (amber-300). Decorative, so it is
#: not held to the text contrast the fills are.
PHASE_2_ACCENT = "#fcd34d"

#: The headline a refile's arrival carries (``post_bluesky.REFILED_HEADLINE``;
#: not imported, since post_bluesky imports this module).
_REFILED_HEADLINE = "Refiled with the ACCC"

#: A Tribunal decision's colour is the colour of what now stands, read from
#: its headline (``post_bluesky.TRIBUNAL_*``, copied for the same reason):
#: a refusal left standing, or a clearance set aside, is red; a clearance,
#: green; a variation (whose headline doesn't say which way) keeps the
#: review's indigo.
_TRIBUNAL_REFUSED = (
    "Competition Tribunal affirms ACCC decision not to clear",
    "Competition Tribunal sets aside ACCC decision to clear",
)
_TRIBUNAL_CLEARED = (
    "Competition Tribunal affirms ACCC decision to clear",
    "Competition Tribunal sets aside ACCC decision and clears acquisition",
    "Competition Tribunal sets aside ACCC decision and clears acquisition with conditions",
)

#: Bold and regular faces, first hit wins. Liberation and DejaVu are on every
#: Ubuntu runner and most dev machines; the last entries cover macOS.
_BOLD_FONTS = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
_REGULAR_FONTS = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)

_MARGIN = 80
_MAX_TITLE_LINES = 3
_TITLE_SIZES = (76, 68, 60, 52, 46)


def tone_for(key: str, headline: str) -> str:
    """Which fill a milestone gets, from its key's kind and its headline.

    A determination's colour comes from the headline, because that is where
    the outcome lives: the same ``determined`` kind is a clearance or a refusal.
    """
    kind = key.rsplit(":", 2)[-2] if key.count(":") >= 2 else ""
    if kind in ("determined", "public-benefit-determined"):
        return "refused" if headline.startswith(("Not approved", "Notification waiver refused")) else "cleared"
    if kind == "ceased":
        return "ceased"
    if kind == "incomplete":
        return "on-hold"
    # A refile is still the "notified" milestone, told apart by its headline,
    # and wears the amber of the site's Refiled badge.
    if kind == "notified" and headline == _REFILED_HEADLINE:
        return "refiled"
    # "recommenced" falls through to "live": the matter is under assessment
    # again, in the same colour as any other live matter.
    # A remedy offer wears phase 2's amber: it answers the ACCC's concerns,
    # the same escalation a referral marks. Its key's kind is numbered
    # (remedy-offer-1); the generic card's is bare.
    if kind == "phase-2" or kind.startswith("remedy-offer"):
        return "phase-2"
    if kind == "tribunal-decided":
        if headline in _TRIBUNAL_REFUSED:
            return "refused"
        if headline in _TRIBUNAL_CLEARED:
            return "cleared"
        return "contested"
    if kind in ("tribunal", "judicial-review"):
        return "contested"
    return "live"


def render_card(
    *, key: str, headline: str, title: str, detail: str, scale: int = 1,
) -> bytes | None:
    """The card as PNG bytes, or ``None`` if it could not be drawn.

    ``scale`` draws the same card with more pixels. Bluesky's stay at 1x (its
    blobs are capped at 1 MB); LinkedIn's are drawn at
    :data:`STATUS_CARD_SCALE`, since LinkedIn re-encodes what it is given.
    """
    bold = _find(_BOLD_FONTS)
    regular = _find(_REGULAR_FONTS)
    if bold is None or regular is None:
        return None
    try:
        return _draw(bold, regular, TONES[tone_for(key, headline)], headline, title, detail,
                     scale=scale)
    except (OSError, ValueError):
        return None


def render_status_card(
    *, kind: str, headline: str,
    kicker: str = "ACCC merger register",
    detail: str = "Every ACCC merger review, tracked",
    portrait: Path | None = None,
    accent: str | None = None,
) -> bytes | None:
    """A matter-agnostic card for one kind of milestone, or ``None``.

    The site's pages share these as their Open Graph image (see
    ``scripts/generate/og_cards.py``), so it carries no matter name: the
    unfurl prints the page title under it. Same layout and colours as the
    per-post card, with the headline in the title's place, drawn at
    :data:`STATUS_CARD_SCALE` times the size. ``kicker`` and ``detail`` are
    the small lines above and below it; a page card (the weekly digest's)
    overrides them. ``portrait`` is a square photo drawn in a ringed circle
    on the right, with the text narrowed to clear it (the author page's card).
    ``accent`` recolours the short rule under the kicker (white by default):
    a Phase 2 outcome keeps its outcome's fill and wears phase 2's amber
    there, so it reads as the same outcome reached the long way round.
    """
    bold = _find(_BOLD_FONTS)
    regular = _find(_REGULAR_FONTS)
    if bold is None or regular is None:
        return None
    try:
        tone = tone_for(f"_:{kind}:_", headline)
        return _draw(bold, regular, TONES[tone], kicker, headline, detail,
                     centre=True, scale=STATUS_CARD_SCALE, portrait=portrait,
                     accent=accent)
    except (OSError, ValueError):
        return None


def _draw(
    bold: str, regular: str, fill: str, headline: str, title: str, detail: str,
    *, centre: bool = False, scale: int = 1, portrait: Path | None = None,
    accent: str | None = None,
) -> bytes:
    # The layout is written at 1x; every length goes through px() so a larger
    # card is the same card with more pixels, not a different layout.
    def px(n: int) -> int:
        return n * scale

    width, height, margin = px(WIDTH), px(HEIGHT), px(_MARGIN)
    image = Image.new("RGB", (width, height), fill)
    draw = ImageDraw.Draw(image)
    text_width = width - 2 * margin
    if portrait is not None:
        text_width -= _paste_portrait(image, portrait, px)

    # Full-opacity tints rather than faded white: contrast has to hold.
    white, soft = "#ffffff", "#f3f4f6"

    headline_font = ImageFont.truetype(bold, px(40))
    headline_lines = _wrap(draw, headline, headline_font, text_width)[:2]
    y = px(70)
    for line in headline_lines:
        draw.text((margin, y), line, font=headline_font, fill=soft)
        y += px(52)
    if accent is None:
        draw.rectangle((margin, y + px(14), margin + px(96), y + px(20)), fill=white)
    else:
        # A coloured rule is drawn longer and thicker, so the colour registers.
        draw.rectangle((margin, y + px(12), margin + px(160), y + px(22)), fill=accent)

    # Largest title size that fits, so a short name is loud and a long one is
    # still whole; only a title that fits at no size is cut.
    title_top, title_bottom = y + px(56), height - px(150)
    for size in _TITLE_SIZES:
        font = ImageFont.truetype(bold, px(size))
        lines = _wrap(draw, title, font, text_width)
        line_height = int(px(size) * 1.18)
        if len(lines) <= _MAX_TITLE_LINES and len(lines) * line_height <= title_bottom - title_top:
            break
    else:
        lines = _wrap(draw, title, font, text_width)
        lines = _ellipsise(draw, lines, font, text_width)
    if centre:
        # A one-line headline on a generic card would otherwise sit high over
        # an empty band; centring it in its space keeps the card balanced.
        block = min(len(lines), _MAX_TITLE_LINES) * line_height
        title_top += max(0, (title_bottom - title_top - block) // 2)
    for line in lines[:_MAX_TITLE_LINES]:
        draw.text((margin, title_top), line, font=font, fill=white)
        title_top += line_height

    detail_font = ImageFont.truetype(regular, px(32))
    detail_line = _wrap(draw, detail, detail_font, text_width)[0] if detail else ""
    draw.text((margin, height - px(118)), detail_line, font=detail_font, fill=soft)

    site_font = ImageFont.truetype(bold, px(30))
    draw.text((margin, height - px(68)), "mergers.fyi", font=site_font, fill=soft)

    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


#: The portrait's diameter and the white ring round it, at 1x.
_PORTRAIT_SIZE = 380
_PORTRAIT_RING = 10


def _paste_portrait(image: Image.Image, path: Path, px) -> int:
    """Draw ``path`` as a ringed circle at the card's right, centred vertically.

    Returns the width it takes from the text column, gap included. The mask
    is drawn oversized and scaled down, so the circle's edge is antialiased.
    """
    diameter, ring = px(_PORTRAIT_SIZE), px(_PORTRAIT_RING)
    outer = diameter + 2 * ring
    left = image.width - px(_MARGIN) - outer
    top = (image.height - outer) // 2

    def circle(size: int) -> Image.Image:
        mask = Image.new("L", (size * 4, size * 4), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
        return mask.resize((size, size), Image.LANCZOS)

    image.paste(Image.new("RGB", (outer, outer), "#ffffff"), (left, top), circle(outer))
    with Image.open(path) as photo:
        photo = photo.convert("RGB").resize((diameter, diameter), Image.LANCZOS)
    image.paste(photo, (left + ring, top + ring), circle(diameter))
    return outer + px(64)


def _find(candidates: tuple[str, ...]) -> str | None:
    return next((path for path in candidates if Path(path).is_file()), None)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    """Greedy word wrap by rendered width. A word wider than the line is split.

    A ``\n`` in ``text`` forces a break, so a caller can choose where a
    phrase splits ("Australian mergers\nin Q3 2026").
    """
    if "\n" in text:
        return [line for part in text.split("\n") for line in _wrap(draw, part, font, width)]
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= width:
            current = trial
            continue
        if current:
            lines.append(current)
        while draw.textlength(word, font=font) > width and len(word) > 1:
            cut = len(word) - 1
            while cut > 1 and draw.textlength(word[:cut], font=font) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        current = word
    if current:
        lines.append(current)
    return lines or [""]


def _ellipsise(draw: ImageDraw.ImageDraw, lines: list[str], font, width: int) -> list[str]:
    """Keep the first ``_MAX_TITLE_LINES`` lines, ending the last with ``…``."""
    kept = lines[:_MAX_TITLE_LINES]
    last = kept[-1].rstrip() + "…" if len(lines) > len(kept) else kept[-1]
    while draw.textlength(last, font=font) > width and len(last) > 1:
        last = last[:-2].rstrip() + "…"
    kept[-1] = last
    return kept
