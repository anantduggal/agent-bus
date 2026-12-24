#!/usr/bin/env python3
"""Makes the pictures in assets/. Text is drawn as outlines, because an SVG shown in a README cannot load a font.

  uv run --no-project --with fonttools --with uharfbuzz docs/make_assets.py --fonts DIR

DIR holds TiroDevanagariSanskrit-Regular.ttf (github.com/TiroTypeworks/Indigo) for the name, and
Barlow-Medium.ttf and Barlow-SemiBold.ttf (github.com/jpt/barlow) for the route."""
import argparse
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ASSETS = Path(__file__).resolve().parent.parent / "assets"

PANEL, LIT = "#16181A", "#F5D21F"
MODES = {
    "light": {"route": "#1F5FBF", "text": "#16181A", "quiet": "#57606A", "ground": "#FFFFFF"},
    "dark": {"route": "#6FA8FF", "text": "#F0F3F6", "quiet": "#9DA7B1", "ground": "#0D1117"},
}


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


class Script:
    """Text as outlines in a font whose letters join and stack, set by HarfBuzz."""

    def __init__(self, path: Path):
        font = TTFont(path)
        self.glyphs, self.order, self.unit = font.getGlyphSet(), font.getGlyphOrder(), font["head"].unitsPerEm
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))

    def draw(self, text: str, x: float, y: float, size: float, fill: str) -> str:
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.font, buffer, {})
        scale, at, out = size / self.unit, 0, []
        for info, place in zip(buffer.glyph_infos, buffer.glyph_positions):
            glyph = self.order[info.codepoint]
            pen = SVGPathPen(self.glyphs, ntos=lambda v: str(round(v)))
            self.glyphs[glyph].draw(pen)
            if pen.getCommands():
                out.append(f'<path transform="translate({at + place.x_offset} {place.y_offset})" d="{pen.getCommands()}"/>')
            at += place.x_advance
        return f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({scale:.4f} -{scale:.4f})">{"".join(out)}</g>'


def svg(w: int, h: int, title: str, body: str, style: str = "") -> str:
    style = f"<style>{style}</style>" if style else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">'
            f"<title>{title}</title>{style}{body}</svg>\n")


def name(mode: str, roman: Script) -> str:
    """The word samvada in Devanagari, nothing else."""
    return svg(630, 300, "संवाद", roman.draw("संवाद", 0, 262, 300, MODES[mode]["text"]))


STOPS = [  # name, what happens there, always on the route?
    ("planner", ["runs agent-bus send"], True),
    ("builder's inbox", ["gets one more line", "in a plain file"], True),
    ("doorbell", ["one short nudge to look"], False),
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
    roman = Script(a.fonts / "TiroDevanagariSanskrit-Regular.ttf")
    made = {}
    for mode in MODES:
        made[f"name-{mode}.svg"] = name(mode, roman)
        made[f"route-{mode}.svg"] = route(mode, False, medium, bold)
        made[f"route-tall-{mode}.svg"] = route(mode, True, medium, bold)
    ASSETS.mkdir(exist_ok=True)
    for file, text in made.items():
        (ASSETS / file).write_text(text)
        print(f"{file} {len(text) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
