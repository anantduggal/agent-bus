#!/usr/bin/env python3
"""Makes the pictures in assets/. Text is drawn as outlines, because an SVG shown in a README cannot load a font.

  uv run --no-project --with fonttools docs/make_assets.py --fonts DIR

DIR holds Barlow-Medium.ttf and Barlow-SemiBold.ttf (github.com/jpt/barlow). The sign's letters are drawn below."""
import argparse
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ASSETS = Path(__file__).resolve().parent.parent / "assets"

PANEL, UNLIT, LIT = "#16181A", "#2B2E30", "#F5D21F"
MODES = {
    "light": {"route": "#1F5FBF", "text": "#16181A", "quiet": "#57606A", "ground": "#FFFFFF"},
    "dark": {"route": "#6FA8FF", "text": "#F0F3F6", "quiet": "#9DA7B1", "ground": "#0D1117"},
}

# The name, two dots to a stroke. Rows 0-3 are above the x-height and rows 14-17 below the line.
BIG = {
    "a": (4, ".######. ######## ......## ......## .####### ######## ##....## ##....## ######## .#######"),
    "g": (4, ".####### ######## ##....## ##....## ##....## ##....## ##....## ##....## ######## .####### "
             "......## ......## ######## .######."),
    "e": (4, ".######. ######## ##....## ##....## ######## ######## ##...... ##...... ######## .#######"),
    "n": (4, "#######. ######## " + "##....## " * 8),
    "t": (0, ".##... .##... .##... .##... ###### ###### " + ".##... " * 6 + ".##### ..####"),
    "-": (8, "###### ######"),
    "b": (0, "##...... " * 4 + "#######. ######## " + "##....## " * 6 + "######## #######."),
    "u": (4, "##....## " * 8 + "######## .#######"),
    "s": (4, ".####### ######## ##...... ##...... #######. .####### ......## ......## ######## #######."),
}
# The second line, one dot to a stroke. Row 0 is the ascender, row 6 the line, rows 7-8 below it.
SMALL = {
    "n": (2, "###. #..# #..# #..# #..#"), "e": (2, ".##. #..# #### #... .###"), "x": (2, "#..# #..# .##. #..# #..#"),
    "t": (0, ".#. .#. ### .#. .#. .#. .##"), "s": (2, ".### #... .##. ...# ###."), "o": (2, ".##. #..# #..# #..# .##."),
    "p": (2, "###. #..# #..# #..# ###. #... #..."), ":": (3, "# . . #"), "b": (0, "#... #... ###. #..# #..# #..# ###."),
    "u": (2, "#..# #..# #..# #..# .###"), "i": (0, "# . # # # # #"), "l": (0, "#. #. #. #. #. #. .#"),
    "d": (0, "...# ...# .### #..# #..# #..# .###"), "r": (2, "#.## ##.. #... #... #..."), " ": (0, "..."),
}


def dots(text: str, font: dict, x: int, y: int, gap: int) -> tuple[list[tuple[int, int]], int]:
    """The lit (column, row) dots of a line of text, and the column where it ends."""
    lit = []
    for ch in text:
        top, art = font[ch]
        rows = art.split()
        lit += [(x + c, y + top + r) for r, row in enumerate(rows) for c, dot in enumerate(row) if dot == "#"]
        x += len(rows[0]) + gap
    return lit, x - gap


class Type:
    """Text as outlines in one font."""

    def __init__(self, path: Path):
        font = TTFont(path)
        self.glyphs, self.cmap, self.unit = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm

    def width(self, text: str, size: float) -> float:
        return sum(self.glyphs[self.cmap[ord(c)]].width for c in text) * size / self.unit

    def draw(self, text: str, x: float, y: float, size: float, fill: str, middle: bool = False) -> str:
        if middle:
            x -= self.width(text, size) / 2
        scale, at, out = size / self.unit, 0, []
        for c in text:
            glyph = self.glyphs[self.cmap[ord(c)]]
            pen = SVGPathPen(self.glyphs, ntos=lambda v: str(round(v)))
            glyph.draw(pen)
            if pen.getCommands():
                out.append(f'<path transform="translate({at})" d="{pen.getCommands()}"/>')
            at += glyph.width
        return f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({scale:.4f} -{scale:.4f})">{"".join(out)}</g>'


def svg(w: int, h: int, title: str, body: str, style: str = "") -> str:
    style = f"<style>{style}</style>" if style else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">'
            f"<title>{title}</title>{style}{body}</svg>\n")


def sign() -> str:
    """The destination sign. Its dots flip once, left to right; without motion it is simply lit."""
    cols, rows, pitch, edge = 100, 38, 12, 14
    name, _ = dots("agent-bus", BIG, 8, 5, 2)
    line, _ = dots("next stop: builder", SMALL, 8, 26, 1)
    w, h = cols * pitch + 2 * edge, rows * pitch + 2 * edge
    columns: dict[int, list[int]] = {}
    for c, r in name + line:
        columns.setdefault(c, []).append(r)
    lit = "".join(
        f'<g style="animation-delay:{0.25 + c * 0.011:.2f}s">'
        + "".join(f'<circle cx="{edge + c * pitch + 6}" cy="{edge + r * pitch + 6}" r="5"/>' for r in sorted(rs)) + "</g>"
        for c, rs in sorted(columns.items()))
    body = (f'<defs><pattern id="d" width="{pitch}" height="{pitch}" patternUnits="userSpaceOnUse" x="{edge}" y="{edge}">'
            f'<circle cx="6" cy="6" r="5" fill="{UNLIT}"/></pattern></defs>'
            f'<rect width="{w}" height="{h}" rx="16" fill="{PANEL}"/>'
            f'<rect x="{edge}" y="{edge}" width="{cols * pitch}" height="{rows * pitch}" fill="url(#d)"/>'
            f'<g class="lit" fill="{LIT}">{lit}</g>')
    style = ("@media (prefers-reduced-motion:no-preference){.lit g{animation:flip .18s steps(3) backwards}}"
             f"@keyframes flip{{from{{fill:{UNLIT}}}}}")
    return svg(w, h, "agent-bus. Next stop: builder", body, style)


STOPS = [  # name, what happens there, always on the route?
    ("planner", ["runs agent-bus send"], True),
    ("builder's inbox", ["gets one more line", "in a plain file"], True),
    ("doorbell", ["one short nudge to look", "Optional: needs Herdr"], False),
    ("builder", ["runs agent-bus read", "and gets to work"], True),
]


def route(mode: str, tall: bool, medium: Type, bold: Type) -> str:
    """One message on its way. The doorbell is the small stop: delivery does not depend on it."""
    m = MODES[mode]
    big, small = (30, 23) if tall else (28, 20)
    w, h = (560, 670) if tall else (1200, 300)
    at = [(40, 40 + i * 175) for i in range(4)] if tall else [(150 + i * 300, 110) for i in range(4)]
    (x0, y0), (x1, y1) = at[0], at[-1]
    out = [f'<path d="M{x0} {y0}L{x1} {y1}" stroke="{m["route"]}" stroke-width="14"/>']
    for (x, y), (name, lines, always) in zip(at, STOPS):
        out.append(f'<circle cx="{x}" cy="{y}" r="{19 if always else 11}" fill="{m["ground"]}" stroke="{m["route"]}" '
                   f'stroke-width="{10 if always else 6}"/>')
        if tall:
            out.append(bold.draw(name, x + 52, y + 10, big, m["text"]))
            out += [medium.draw(t, x + 52, y + 42 + i * 29, small, m["quiet"]) for i, t in enumerate(lines)]
        else:
            out.append(bold.draw(name, x, y + 66, big, m["text"], middle=True))
            out += [medium.draw(t, x, y + 98 + i * 26, small, m["quiet"], middle=True) for i, t in enumerate(lines)]
    says, size = "tests pass, your turn", 24
    wide = bold.width(says, size) + 36
    if tall:  # beside the line, pointing at it
        cx, cy = x0 + 28, y0 + 66
        tip = f"M{cx} {cy + 13}v18l-14 -9z"
    else:  # above the line, pointing down at it
        cx, cy = x0 + 150 - wide / 2, 24
        tip = f"M{x0 + 141} {cy + 43}h18l-9 14z"
    out.append(f'<rect x="{cx:.0f}" y="{cy}" width="{wide:.0f}" height="44" rx="6" fill="{LIT}"/><path d="{tip}" fill="{LIT}"/>')
    out.append(bold.draw(says, cx + 18, cy + 31, size, PANEL))
    title = "A message goes from planner to a file, builder's inbox. A doorbell may nudge builder, who then reads it."
    return svg(w, h, title, "".join(out))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fonts", type=Path, required=True)
    a = ap.parse_args()
    medium, bold = Type(a.fonts / "Barlow-Medium.ttf"), Type(a.fonts / "Barlow-SemiBold.ttf")
    made = {"sign.svg": sign()}
    for mode in MODES:
        made[f"route-{mode}.svg"] = route(mode, False, medium, bold)
        made[f"route-tall-{mode}.svg"] = route(mode, True, medium, bold)
    ASSETS.mkdir(exist_ok=True)
    for name, text in made.items():
        (ASSETS / name).write_text(text)
        print(f"{name} {len(text) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
