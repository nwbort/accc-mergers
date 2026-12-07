"""The ``/merged`` link card, drawn in the deck's own shape language.

Every other page card goes through
:func:`scripts.atproto.card_image.render_status_card`, which is deliberately
plain: it has to work for 16 milestones and five pages without saying anything
about any of them. Australia Merged is the one page that *is* a look, so its
card is drawn here instead, out of the same Material shapes the deck wears —
the cleared seal, the refused cookie, the ceased gem — scattered over the
opening card's green.

The shapes are the ones in ``frontend/src/utils/materialShapes.js``, as the
same radius-by-angle functions: a shape is ``r(theta)`` on the unit circle,
sampled and joined. Keeping the maths identical is what makes the card read as
a frame of the page rather than as a picture of it. The scatter is a fixed
list rather than a random one, so the PNG is byte-stable and redrawing it with
nothing changed is not a diff.

No figures on it. The card is drawn by hand (``python -m
scripts.generate.og_cards``) and a number baked into a shared image goes stale
somewhere nobody is looking; the deck itself is one tap away and always right.
"""

from __future__ import annotations

import io
import math

from PIL import Image, ImageDraw, ImageFont

from scripts.atproto.card_image import (
    HEIGHT,
    WIDTH,
    _BOLD_FONTS,
    _REGULAR_FONTS,
    _find,
)

#: The card is drawn at this multiple of the 1200x630 layout, as the other
#: page cards are, and the shapes at a further multiple of that before being
#: scaled back down — PIL's polygon has no antialiasing of its own.
SCALE = 2
SUPERSAMPLE = 3

#: The opening card's sheet (``m3-primary``), so the link and the page it
#: opens are the same green.
GROUND = "#335145"

#: Confetti colours, all of them tones the deck already uses: the light
#: containers a card can wear, the site's accent, phase 2's amber and the
#: refused red. One red piece, and a small one — the year was 294 clearances
#: against 3 refusals, and a scatter that reads the other way round would be
#: the only thing on the card that is not true.
CONFETTI = {
    "mint": "#aff0d5",      # m3-primary-container
    "cyan": "#b9f2fd",      # m3-tertiary-container
    "sage": "#cee9db",      # m3-secondary-container
    "accent": "#10b981",    # the site's accent
    "amber": "#fbbf24",     # phase 2
    "red": "#b91c1c",       # refused
}


def _cookie(n: int, depth: float, rotation: float = -math.pi / 2):
    """n round lobes with narrower valleys between them."""
    return lambda t: 1 - depth * (1 - abs(math.cos(n * (t - rotation) / 2)))


def _polygon(n: int, rounding: float = 0.3, rotation: float = -math.pi / 2):
    """A regular n-gon with rounded corners, as the JS builds it.

    Each corner's arc is centred far enough in that its outer edge meets the
    unit circle; the radius at an angle is read off the densely sampled
    outline. Slower than a closed form and simpler to keep in step with the
    original, which is what matters for a card drawn once.
    """
    half = math.pi / n
    rho = rounding * math.sin(half)
    centre_r = 1 - rho / math.cos(half)
    polar: list[tuple[float, float]] = []
    corners = [rotation + (k * 2 * math.pi) / n for k in range(n)]
    for k, a in enumerate(corners):
        cx, cy = math.cos(a) * centre_r, math.sin(a) * centre_r
        for j in range(25):
            phi = a - half + (j / 24) * 2 * half
            polar.append((cx + math.cos(phi) * rho, cy + math.sin(phi) * rho))
        b = corners[(k + 1) % n]
        nxt = (math.cos(b) * centre_r + math.cos(b - half) * rho,
               math.sin(b) * centre_r + math.sin(b - half) * rho)
        last = polar[-1]
        for j in range(1, 40):
            polar.append((last[0] + (nxt[0] - last[0]) * j / 40,
                          last[1] + (nxt[1] - last[1]) * j / 40))
    table = [(math.atan2(y, x), math.hypot(x, y)) for x, y in polar]

    def radius(t: float) -> float:
        best, gap = table[0], math.inf
        for angle, r in table:
            delta = abs(math.atan2(math.sin(angle - t), math.cos(angle - t)))
            if delta < gap:
                gap, best = delta, (angle, r)
        return best[1]

    return radius


#: The same silhouettes as the deck's ``RADII``, by the names it uses.
SHAPES = {
    "sunny": lambda t: 1 + 0.07 * math.cos(8 * (t + math.pi / 2)),
    "cookie4": _cookie(4, 0.45, math.pi / 4),
    "cookie6": _cookie(6, 0.09),
    "cookie12": _cookie(12, 0.06),
    "clover4": lambda t: 0.62 + 0.38 * abs(math.cos(2 * (t - math.pi / 4))) ** 0.6,
    "gem": _polygon(6, 0.3),
    "pentagon": _polygon(5, 0.35),
}

#: The scatter, as (shape, colour, centre x, centre y, radius, turn), in 1x
#: layout units. Written out rather than generated so the card is the same
#: every time it is drawn. They sit clear of the text column and several run
#: off the edge, which is what stops a scatter reading as a border.
PIECES: tuple[tuple[str, str, int, int, int, float], ...] = (
    # The right-hand cluster, biggest first.
    ("sunny", "mint", 1010, 196, 132, 0.00),
    ("cookie4", "amber", 1148, 432, 104, 0.18),
    ("gem", "cyan", 902, 452, 74, 0.10),
    ("cookie12", "accent", 1036, 586, 86, 0.00),
    ("clover4", "sage", 848, 640, 58, 0.30),
    ("pentagon", "mint", 1196, 300, 58, 0.12),
    ("cookie6", "cyan", 900, 596, 44, 0.00),
    # The refusals, in the shape a refusal wears everywhere on the site. It
    # gets clean air rather than a corner: one mark that is not a clearance
    # is the whole point of it being on the card at all.
    ("cookie4", "red", 836, 294, 52, 0.10),
    # Edge pieces, part of each off the canvas. Nothing on the left below
    # the rule: that half is the text column all the way to the footer.
    ("cookie12", "sage", 1222, 92, 92, 0.00),
    ("gem", "amber", 1214, 10, 44, 0.08),
    ("sunny", "accent", 36, 40, 52, 0.00),
    ("cookie4", "cyan", 168, -18, 38, 0.22),
)


def _outline(radius, cx: float, cy: float, size: float, turn: float,
             samples: int = 240) -> list[tuple[float, float]]:
    """One shape as a polygon: ``r(theta)`` sampled right round the circle."""
    points = []
    for i in range(samples):
        t = (i / samples) * 2 * math.pi
        r = radius(t) * size
        angle = t + turn * 2 * math.pi
        points.append((cx + math.cos(angle) * r, cy + math.sin(angle) * r))
    return points


def render() -> bytes | None:
    """The card as PNG bytes, or ``None`` where no usable font was found."""
    bold, regular = _find(_BOLD_FONTS), _find(_REGULAR_FONTS)
    if bold is None or regular is None:
        return None

    def px(n: float) -> int:
        return int(n * SCALE)

    width, height = px(WIDTH), px(HEIGHT)
    card = Image.new("RGB", (width, height), GROUND)

    # The shapes are drawn oversized and scaled back, because PIL's polygon
    # has hard edges and these are all curve.
    big = Image.new("RGBA", (width * SUPERSAMPLE, height * SUPERSAMPLE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(big)
    for shape, colour, cx, cy, size, turn in PIECES:
        scale = SCALE * SUPERSAMPLE
        pen.polygon(
            _outline(SHAPES[shape], cx * scale, cy * scale, size * scale, turn),
            fill=CONFETTI[colour],
        )
    card.paste(
        big.resize((width, height), Image.LANCZOS),
        (0, 0),
        big.resize((width, height), Image.LANCZOS),
    )

    draw = ImageDraw.Draw(card)
    margin = px(70)
    white, soft = "#ffffff", "#e8f0ea"

    kicker = ImageFont.truetype(bold, px(40))
    draw.text((margin, px(142)), "2026 year in review", font=kicker, fill=soft)
    draw.rectangle((margin, px(206), margin + px(96), px(212)), fill=white)

    title = ImageFont.truetype(bold, px(104))
    draw.text((margin, px(254)), "Australia", font=title, fill=white)
    draw.text((margin, px(374)), "Merged", font=title, fill=white)

    detail = ImageFont.truetype(regular, px(34))
    draw.text((margin, px(506)), "Year one of mandatory merger control",
              font=detail, fill=soft)

    site = ImageFont.truetype(bold, px(30))
    draw.text((margin, px(566)), "mergers.fyi", font=site, fill=soft)

    out = io.BytesIO()
    card.save(out, format="PNG", optimize=True)
    return out.getvalue()


# --------------------------------------------------------------------------
# the digest email's promo art
# --------------------------------------------------------------------------

#: The confetti column of the digest email's Australia Merged promo, in CSS
#: pixels. The email can't draw shapes itself — classic Outlook renders with
#: Word, which has no clip-path, SVG or background images — so the shapes go
#: in as one picture and everything else on the card is table markup.
EMAIL_ART_WIDTH, EMAIL_ART_HEIGHT = 190, 230

#: Drawn at twice its CSS size for high-density screens.
EMAIL_ART_SCALE = 2

#: The scatter for that column, as PIECES, in CSS pixels. Fixed for the same
#: reason PIECES is: redrawing it with nothing changed must not be a diff.
#: Pieces run off the right, top and bottom edges, which are the card's own
#: edges; the left edge borders the text, so nothing crosses it.
EMAIL_PIECES: tuple[tuple[str, str, int, int, int, float], ...] = (
    ("sunny", "mint", 118, 58, 56, 0.00),
    ("cookie4", "amber", 176, 168, 46, 0.18),
    ("gem", "cyan", 70, 150, 28, 0.10),
    ("cookie12", "accent", 112, 222, 30, 0.00),
    ("pentagon", "sage", 186, 20, 20, 0.12),
    ("cookie6", "cyan", 182, 98, 12, 0.00),
    # One small red piece, as on the link card.
    ("cookie4", "red", 40, 76, 15, 0.10),
    ("clover4", "sage", 30, 216, 20, 0.30),
)


def render_email_art() -> bytes:
    """The promo's confetti column as PNG bytes, on the card's own green.

    No text, so no fonts: unlike :func:`render` it always draws. The ground is
    painted in rather than left transparent so the picture matches the cell
    it sits in in every client, dark-mode inverters included.
    """
    scale = EMAIL_ART_SCALE
    width, height = EMAIL_ART_WIDTH * scale, EMAIL_ART_HEIGHT * scale
    art = Image.new("RGB", (width, height), GROUND)
    big = Image.new("RGBA", (width * SUPERSAMPLE, height * SUPERSAMPLE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(big)
    for shape, colour, cx, cy, size, turn in EMAIL_PIECES:
        k = scale * SUPERSAMPLE
        pen.polygon(_outline(SHAPES[shape], cx * k, cy * k, size * k, turn), fill=CONFETTI[colour])
    small = big.resize((width, height), Image.LANCZOS)
    art.paste(small, (0, 0), small)
    out = io.BytesIO()
    art.save(out, format="PNG", optimize=True)
    return out.getvalue()
