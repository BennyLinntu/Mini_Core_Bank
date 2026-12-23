"""A small drawing kit for the pictures in the documentation.

GitHub draws Mermaid charts, but without icons. This kit writes SVG files with icons instead, once
for the light theme and once for the dark theme. It needs nothing outside the standard library.
"""

import itertools
import re
from collections.abc import Iterable
from collections.abc import Sequence as Row
from dataclasses import dataclass, field
from functools import cache
from html import escape
from pathlib import Path

ICONS = Path(__file__).parent.parent / "assets" / "icons"
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

type Points = Row[tuple[float, float]]

# Each tone is a pair: the soft background of the icon and the strong colour.
THEMES: dict[str, dict[str, str]] = {
    "light": {
        "paper": "#f5f8f7",
        "group": "#e9efed",
        "panel": "#ffffff",
        "line": "#d3dcd9",
        "ink": "#14232b",
        "soft": "#52646b",
        "wire": "#7b8d92",
        "step": "#dcf2ee #0b7a69",
        "ask": "#fcefd2 #925700",
        "stop": "#fde5e2 #b3261e",
        "good": "#def3e3 #1a7437",
        "data": "#e0ebfb #1f5fbf",
        "people": "#ece6fb #6a45c2",
        "plain": "#e9eeec #52646b",
    },
    "dark": {
        "paper": "#10181b",
        "group": "#182326",
        "panel": "#1b272b",
        "line": "#33454a",
        "ink": "#e8f0ee",
        "soft": "#a3b5b3",
        "wire": "#80959a",
        "step": "#12392f #5fd0b8",
        "ask": "#3d2c0b #f2bb55",
        "stop": "#451c19 #ff9187",
        "good": "#163a22 #74d391",
        "data": "#182d52 #86b6ff",
        "people": "#2e2450 #bda7ff",
        "plain": "#26353a #a3b5b3",
    },
}


def text_width(words: str, size: float, *, bold: bool = False, mono: bool = False) -> float:
    """Estimate the width of a line. Readers have different fonts, so this errs on the wide side."""
    if mono:
        return len(words) * size * 0.61
    total = 0.0
    for letter in words:
        if letter in "iljtfrI.,:;'|!()[] /-":
            total += 0.33
        elif letter in "mwMW@%":
            total += 0.88
        elif letter.isupper() or letter.isdigit() or letter in "_=<>+&?":
            total += 0.66
        else:
            total += 0.555
    return total * size * (1.06 if bold else 1.0)


def wrap(words: str, width: float, size: float, *, bold: bool = False) -> list[str]:
    lines: list[str] = []
    for part in words.split("\n") if words else []:
        line = ""
        for word in part.split(" "):
            longer = f"{line} {word}".strip()
            if line and text_width(longer, size, bold=bold) > width:
                lines.append(line)
                line = word
            else:
                line = longer
        if text_width(line, size, bold=bold) > width:
            raise ValueError(f"This does not fit: {line!r}")
        lines.append(line)
    return lines


@cache
def icon_body(name: str) -> tuple[str, str | None]:
    """The shapes of an icon, and its brand colour if it is a logo."""
    source = (ICONS / f"{name}.svg").read_text(encoding="utf-8")
    found = re.search(r"<svg([^>]*)>(.*)</svg>", source, re.S)
    if not found:
        raise ValueError(f"{name}.svg is not an icon")
    fill = re.search(r'fill="(#[0-9A-Fa-f]{6})"', found[1])
    return re.sub(r"<title>.*?</title>", "", found[2].strip()), fill[1] if fill else None


def rounded(points: Points, radius: float = 10) -> str:
    """A line through the points, with round corners."""
    path = f"M{points[0][0]:g} {points[0][1]:g}"
    for before, corner, after in zip(points, points[1:], points[2:], strict=False):
        ends = []
        for other in (before, after):
            dx, dy = other[0] - corner[0], other[1] - corner[1]
            length = abs(dx) + abs(dy)
            r = min(radius, length / 2)
            ends.append((corner[0] + dx / length * r, corner[1] + dy / length * r))
        (ax, ay), (bx, by) = ends
        path += f"L{ax:g} {ay:g}Q{corner[0]:g} {corner[1]:g} {bx:g} {by:g}"
    return path + f"L{points[-1][0]:g} {points[-1][1]:g}"


class Canvas:
    """Collects shapes. Everything on it uses the colours of one theme."""

    def __init__(self, theme: str, width: float, height: float, title: str) -> None:
        self.colours, self.width, self.height, self.title = THEMES[theme], width, height, title
        self.shapes: list[str] = []
        self.box(0.5, 0.5, width - 1, height - 1, fill="paper", radius=16)

    def tone(self, name: str) -> tuple[str, str]:
        soft, strong = self.colours[name].split()
        return soft, strong

    def text(
        self,
        x: float,
        y: float,
        words: str,
        *,
        size: float = 13,
        bold: bool = False,
        colour: str = "ink",
        anchor: str = "start",
        mono: bool = False,
    ) -> None:
        fill = self.colours[colour] if " " not in self.colours[colour] else self.tone(colour)[1]
        family = f' font-family="{MONO}"' if mono else ""
        self.shapes.append(
            f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{600 if bold else 400}" '
            f'fill="{fill}" text-anchor="{anchor}"{family}>{escape(words, quote=False)}</text>'
        )

    def box(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = "panel",
        line: str = "line",
        radius: float = 12,
        dashed: bool = False,
    ) -> None:
        stroke = self.colours[line].split()[-1]
        dash = ' stroke-dasharray="6 5"' if dashed else ""
        if line != "line":
            dash += ' stroke-opacity="0.55"'
        self.shapes.append(
            f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{radius:g}" '
            f'fill="{self.colours[fill].split()[0]}" stroke="{stroke}"{dash}/>'
        )

    def icon(self, name: str, x: float, y: float, size: float, tone: str) -> None:
        body, brand = icon_body(name)
        strong = self.tone(tone)[1]
        if brand and self.colours is THEMES["dark"]:
            brand = strong  # Most brand colours are too dark to see here.
        paint = (
            f'fill="{brand}"'
            if brand
            else f'fill="none" stroke="{strong}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
        )
        self.shapes.append(
            f'<g transform="translate({x:g} {y:g}) scale({size / 24:g})" {paint}>{body}</g>'
        )

    def tile(
        self, name: str, cx: float, cy: float, tone: str, *, size: float = 38, ask: bool = False
    ) -> None:
        """An icon on a coloured square. A question gets a diamond, as in every flowchart."""
        soft, _ = self.tone(tone)
        side = size * (0.84 if ask else 1)
        turn = f' transform="rotate(45 {cx:g} {cy:g})"' if ask else ""
        self.shapes.append(
            f'<rect x="{cx - side / 2:g}" y="{cy - side / 2:g}" width="{side:g}" height="{side:g}" '
            f'rx="{7 if ask else 10}" fill="{soft}"{turn}/>'
        )
        inner = size * 0.55
        self.icon(name, cx - inner / 2, cy - inner / 2, inner, tone)

    def badge(self, number: int, cx: float, cy: float, tone: str = "step") -> None:
        _, strong = self.tone(tone)
        self.shapes.append(f'<circle cx="{cx:g}" cy="{cy:g}" r="11" fill="{strong}"/>')
        self.text(cx, cy + 4, str(number), size=12, bold=True, colour="panel", anchor="middle")

    def wire(
        self,
        points: Points,
        *,
        tone: str = "wire",
        dashed: bool = False,
        tip: bool = True,
        both: bool = False,
    ) -> None:
        colour = self.colours[tone].split()[-1]
        dash = ' stroke-dasharray="5 5"' if dashed else ""
        self.shapes.append(
            f'<path d="{rounded(points)}" fill="none" stroke="{colour}" stroke-width="1.75"{dash}/>'
        )
        if tip:
            self.tip(points[-2], points[-1], colour)
        if both:
            self.tip(points[1], points[0], colour)

    def tip(self, before: tuple[float, float], end: tuple[float, float], colour: str) -> None:
        (ax, ay), (x, y) = before, end
        length = abs(x - ax) + abs(y - ay)
        dx, dy = (x - ax) / length, (y - ay) / length
        self.shapes.append(
            f'<path d="M{x:g} {y:g}L{x - 9 * dx - 5 * dy:g} {y - 9 * dy + 5 * dx:g}'
            f'L{x - 9 * dx + 5 * dy:g} {y - 9 * dy - 5 * dx:g}z" fill="{colour}"/>'
        )

    def label(self, cx: float, cy: float, words: str, *, on: str = "paper") -> None:
        """Words on a line. The background hides the line behind them."""
        lines = words.split("\n")
        width = max(text_width(line, 12.5, bold=True) for line in lines) + 14
        height = 16 * len(lines) + 6
        self.shapes.append(
            f'<rect x="{cx - width / 2:g}" y="{cy - height / 2:g}" width="{width:g}" '
            f'height="{height:g}" rx="8" fill="{self.colours[on]}"/>'
        )
        for number, line in enumerate(lines):
            y = cy - height / 2 + 15.5 + number * 16
            self.text(cx, y, line, size=12.5, bold=True, colour="soft", anchor="middle")

    def svg(self) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width:g} {self.height:g}" '
            f'width="{self.width:g}" height="{self.height:g}" role="img" font-family="{FONT}">'
            f"<title>{escape(self.title)}</title>{''.join(self.shapes)}</svg>\n"
        )


@dataclass
class Card:
    """One step: an icon, a title and a few words. Column and row may be fractions."""

    column: float
    row: float
    icon: str
    title: str
    detail: str = ""
    tone: str = "step"
    ask: bool = False
    pill: bool = False
    number: int = 0
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    title_lines: list[str] = field(default_factory=list)
    detail_lines: list[str] = field(default_factory=list)

    def point(self, side: str, shift: float = 0) -> tuple[float, float]:
        return {
            "l": (self.x, self.y + self.h / 2 + shift),
            "r": (self.x + self.w, self.y + self.h / 2 + shift),
            "t": (self.x + self.w / 2 + shift, self.y),
            "b": (self.x + self.w / 2 + shift, self.y + self.h),
        }[side]


@dataclass
class Link:
    start: str
    end: str
    label: str = ""
    sides: str = ""
    dashed: bool = False
    tip: bool = True
    both: bool = False
    bend: float = 0
    leave: float = 0
    enter: float = 0
    segment: int | None = None


@dataclass
class Group:
    title: str
    icon: str
    cards: list[str]
    tone: str = "plain"


TITLE, DETAIL = 15, 13
TITLE_LINE, DETAIL_LINE = 20, 18


class Flow:
    """A flowchart on a grid. `stack` puts the icon above the words, for narrow columns."""

    def __init__(
        self,
        title: str,
        *,
        columns: int,
        gap: tuple[float, float] = (56, 48),
        width: float = 1000,
        margin: float = 28,
        stack: bool = False,
        above: float = 0,
        below: float = 0,
    ) -> None:
        self.title, self.gap, self.width, self.margin, self.stack = title, gap, width, margin, stack
        self.above, self.below = above, below
        self.card_width = (width - 2 * margin - (columns - 1) * gap[0]) / columns
        self.cards: dict[str, Card] = {}
        self.links: list[Link] = []
        self.groups: list[Group] = []

    def add(self, key: str, card: Card) -> None:
        self.cards[key] = card

    def link(self, *path: str, **options: object) -> None:
        """Connect two or more cards, one after the other."""
        for start, end in itertools.pairwise(path):
            self.links.append(Link(start, end, **options))  # type: ignore[arg-type]

    def group(self, title: str, icon: str, cards: Iterable[str], tone: str = "plain") -> None:
        self.groups.append(Group(title, icon, list(cards), tone))

    def _measure(self, card: Card) -> None:
        room = self.card_width - (28 if self.stack else 78 + (10 if card.pill or card.ask else 0))
        card.w = self.card_width
        card.title_lines = wrap(card.title, room, TITLE, bold=True)
        card.detail_lines = wrap(card.detail, room, DETAIL)
        words = len(card.title_lines) * TITLE_LINE + len(card.detail_lines) * DETAIL_LINE
        card.h = 14 + 38 + 8 + words + 14 if self.stack else max(38, words) + 26

    def _place(self) -> float:
        for card in self.cards.values():
            self._measure(card)
        tallest = max(card.h for card in self.cards.values())
        rows = int(max(card.row for card in self.cards.values())) + 1
        heights = [
            max((c.h for c in self.cards.values() if c.row == row), default=tallest)
            for row in range(rows)
        ]
        first = {key for key, card in self.cards.items() if card.row == 0}
        above = 28 if any(first & set(group.cards) for group in self.groups) else 0
        centres, y = [], self.margin + self.above + above
        for height in heights:
            centres.append(y + height / 2)
            y += height + self.gap[1]
        for card in self.cards.values():
            low = int(card.row)
            part = card.row - low
            high = min(low + 1, rows - 1)
            centre = centres[low] * (1 - part) + centres[high] * part
            if not part:
                card.h = heights[low]
            card.x = self.margin + card.column * (self.card_width + self.gap[0])
            card.y = centre - card.h / 2
        last = max(self.cards.values(), key=lambda card: card.y + card.h)
        grouped = any(
            self.cards[key].row == last.row for group in self.groups for key in group.cards
        )
        return last.y + last.h + self.margin + self.below + (12 if grouped else 0)

    def _route(self, link: Link) -> list[tuple[float, float]]:
        a, b = self.cards[link.start], self.cards[link.end]
        sides = link.sides
        if not sides:
            if a.row == b.row:
                sides = "rl" if a.column < b.column else "lr"
            else:
                sides = "bt" if a.row < b.row else "tb"
        p, q = a.point(sides[0], link.leave), b.point(sides[1], link.enter)
        flat = sides[0] in "lr", sides[1] in "lr"
        if sides[0] == sides[1]:
            out = 24 + link.bend
            if flat[0]:
                x = max(p[0], q[0]) + out if sides[0] == "r" else min(p[0], q[0]) - out
                return [p, (x, p[1]), (x, q[1]), q]
            y = max(p[1], q[1]) + out if sides[0] == "b" else min(p[1], q[1]) - out
            return [p, (p[0], y), (q[0], y), q]
        if flat == (True, True):
            if abs(p[1] - q[1]) < 1:
                return [p, q]
            x = (p[0] + q[0]) / 2 + link.bend
            return [p, (x, p[1]), (x, q[1]), q]
        if flat == (False, False):
            y = (p[1] + q[1]) / 2 + link.bend
            if abs(p[0] - q[0]) < 1:
                return [p, (p[0], y), q] if link.bend else [p, q]
            return [p, (p[0], y), (q[0], y), q]
        return [p, (q[0], p[1]) if flat[0] else (p[0], q[1]), q]

    def draw(self, theme: str) -> Canvas:
        height = self._place()
        canvas = Canvas(theme, self.width, height, self.title)
        for group in self.groups:
            inside = [self.cards[key] for key in group.cards]
            left, top = min(c.x for c in inside) - 14, min(c.y for c in inside) - 40
            right, bottom = max(c.x + c.w for c in inside) + 14, max(c.y + c.h for c in inside) + 14
            canvas.box(left, top, right - left, bottom - top, fill="group", radius=16, dashed=True)
            canvas.icon(group.icon, left + 14, top + 11, 17, group.tone)
            canvas.text(left + 38, top + 25, group.title, bold=True, colour="soft")
        labels = []
        for link in self.links:
            points = self._route(link)
            canvas.wire(points, dashed=link.dashed, tip=link.tip, both=link.both)
            if link.label:
                pairs = list(itertools.pairwise(points))
                longest = max(
                    range(len(pairs)),
                    key=lambda n: sum(
                        abs(u - v) for u, v in zip(pairs[n][0], pairs[n][1], strict=True)
                    ),
                )
                p, q = pairs[longest if link.segment is None else link.segment]
                labels.append(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, link.label))
        for card in self.cards.values():
            self._draw_card(canvas, card)
        for x, y, words in labels:
            canvas.label(x, y, words)
        return canvas

    def _draw_card(self, canvas: Canvas, card: Card) -> None:
        edge = card.tone if card.ask or card.tone in ("stop", "good") else "line"
        canvas.box(
            card.x, card.y, card.w, card.h, line=edge, radius=card.h / 2 if card.pill else 12
        )
        words = len(card.title_lines) * TITLE_LINE + len(card.detail_lines) * DETAIL_LINE
        if self.stack:
            x, anchor = card.x + card.w / 2, "middle"
            top = card.y + (card.h - 46 - words) / 2
            canvas.tile(card.icon, x, top + 19, card.tone, ask=card.ask)
            y = top + 46
        else:
            indent = 5 if card.pill or card.ask else 0
            x, anchor = card.x + 62 + indent * 1.6, "start"
            canvas.tile(
                card.icon, card.x + 32 + indent, card.y + card.h / 2, card.tone, ask=card.ask
            )
            y = card.y + (card.h - words) / 2
        for line in card.title_lines:
            canvas.text(x, y + 15, line, size=TITLE, bold=True, anchor=anchor)
            y += TITLE_LINE
        for line in card.detail_lines:
            canvas.text(x, y + 13, line, size=DETAIL, colour="soft", anchor=anchor)
            y += DETAIL_LINE
        if card.number:
            canvas.badge(card.number, card.x + 2, card.y + 2, card.tone)


class Sequence:
    """Who says what to whom, from top to bottom."""

    def __init__(self, title: str, *, width: float = 1000, head: float = 150) -> None:
        self.title, self.width, self.head = title, width, head
        self.people: list[tuple[str, str, str, str]] = []
        self.steps: list[tuple[str, ...]] = []

    def person(self, key: str, icon: str, name: str, tone: str = "step") -> None:
        self.people.append((key, icon, name, tone))

    def say(self, start: str, end: str, words: str, *, reply: bool = False) -> None:
        self.steps.append(("say", start, end, words, "reply" if reply else ""))

    def do(self, who: str, words: str) -> None:
        self.steps.append(("do", who, words))

    def note(self, start: str, end: str, words: str, icon: str = "") -> None:
        self.steps.append(("note", start, end, words, icon))

    def frame(self, words: str, icon: str) -> None:
        self.steps.append(("frame", words, icon))

    def other(self, words: str, icon: str) -> None:
        self.steps.append(("other", words, icon))

    def end(self) -> None:
        self.steps.append(("end",))

    def draw(self, theme: str) -> Canvas:
        margin, top = 28, 28
        gap = (self.width - 2 * margin - self.head) / (len(self.people) - 1)
        centre = {p[0]: margin + self.head / 2 + n * gap for n, p in enumerate(self.people)}
        sizes = {"say": 46, "do": 40, "note": 46, "frame": 46, "other": 48, "end": 20}
        life_top = top + 92
        height = life_top + 12 + sum(sizes[s[0]] for s in self.steps) + 34
        canvas = Canvas(theme, self.width, height, self.title)
        # Frames lie at the back, so find where each one starts and ends first.
        y, opened = life_top + 12, 0.0
        for step in self.steps:
            if step[0] == "frame":
                opened = y + 8
            if step[0] == "end":
                canvas.box(
                    margin - 12,
                    opened,
                    self.width - 2 * margin + 24,
                    y + 8 - opened,
                    fill="group",
                    dashed=True,
                )
            y += sizes[step[0]]
        for key, icon, name, tone in self.people:
            x = centre[key]
            canvas.shapes.append(
                f'<path d="M{x:g} {life_top:g}V{height - 26:g}" stroke="{canvas.colours["line"]}" '
                'stroke-width="2" stroke-dasharray="3 6" stroke-linecap="round"/>'
            )
            canvas.box(x - self.head / 2, top, self.head, 92)
            canvas.tile(icon, x, top + 32, tone)
            wrap(name, self.head - 16, 14, bold=True)
            canvas.text(x, top + 76, name, size=14, bold=True, anchor="middle")
        y, number, in_frame = life_top + 12, 0, False
        for step in self.steps:
            size, on = sizes[step[0]], "group" if in_frame else "paper"
            if step[0] == "say":
                _, start, end, words, reply = step
                number += 1
                a, b = centre[start], centre[end]
                way = 1 if b > a else -1
                line_y = y + 34
                canvas.wire(
                    [(a + 13 * way, line_y), (b - 4 * way, line_y)],
                    dashed=bool(reply),
                    tone="wire" if reply else "step",
                )
                canvas.badge(number, a, line_y, "plain" if reply else "step")
                canvas.label((a + b) / 2 + 6 * way, y + 18, words, on=on)
            elif step[0] == "do":
                _, who, words = step
                number += 1
                x = centre[who]
                wide = text_width(words, 13) + 48
                left = min(max(x - 24, margin), self.width - margin - wide)
                canvas.box(left, y + 5, wide, 30, radius=15)
                canvas.badge(number, left + 16, y + 20)
                canvas.text(left + 34, y + 24.5, words)
            elif step[0] == "note":
                _, start, end, words, icon = step
                a, b = centre[start], centre[end]
                wide = max(text_width(words, 13) + (52 if icon else 28), abs(b - a) + 40)
                left = min(max((a + b - wide) / 2, margin), self.width - margin - wide)
                canvas.box(left, y + 8, wide, 32, fill="ask", line="ask", radius=8)
                at = left + wide / 2
                if icon:
                    canvas.icon(icon, at - text_width(words, 13) / 2 - 10, y + 16, 16, "ask")
                    at += 10
                canvas.text(at, y + 28.5, words, anchor="middle")
            elif step[0] in ("frame", "other"):
                in_frame = True
                if step[0] == "other":
                    canvas.wire(
                        [(margin - 12, y + 12), (self.width - margin + 12, y + 12)],
                        dashed=True,
                        tip=False,
                        tone="line",
                    )
                base = y + (31 if step[0] == "frame" else 36)
                wide = text_width(step[1], 13, bold=True) + 44
                canvas.box(margin, base - 17, wide, 26, radius=8)
                canvas.icon(step[2], margin + 9, base - 12, 16, "step")
                canvas.text(margin + 32, base + 0.5, step[1], bold=True)
            else:
                in_frame = False
            y += size
        return canvas
