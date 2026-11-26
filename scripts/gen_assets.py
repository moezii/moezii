"""Render the GitHub profile card as a self-contained SVG bento sheet.

Edit profile.json for copy. Run `python scripts/gen_assets.py` to render.
Add --refresh-streaks to fetch the public streak provider used by the README.
Only aggregate contribution counts and dates are saved. No token is required.
"""

import argparse
from datetime import date, datetime, timezone
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'SF Mono', 'Cascadia Mono', Consolas, 'Liberation Mono', monospace"

# Pure neutral obsidian palette — blends cleanly on GitHub dark and frames crisply on light.
CANVAS_BG = "#0a0a0c"
CANVAS_BORDER = "#222227"
CARD_BG = "#111114"
CARD_BORDER = "#222228"
HAIRLINE = "#1e1e24"
PILL_BG = "#17171c"
PILL_BORDER = "#27272f"
TEXT_PRIMARY = "#f4f4f6"
TEXT_BODY = "#b4b4c0"
TEXT_EMPH = "#f4f4f6"
TEXT_MUTED = "#767682"
TEXT_DIM = "#52525c"
ACCENT = "#34d399"

# Curated anchor phrases lifted to pure white so paragraphs scan cleanly without over-bolding.
EMPHASIS_PHRASES = (
    "Systems software engineer",
    "Distributed systems",
    "Native clients",
    "Embedded systems",
    "Network infrastructure",
    "Windows internals and APIs",
    "Authentication and WAF bypasses",
    "Cloud IAM misconfigurations",
    "Software supply chain",
)

STACK_GROUPS = (
    ("SYSTEMS & BACKEND", 0, 4),
    ("WEB & MOBILE", 4, 6),
    ("MESSAGING & DATA", 6, 9),
    ("INFRA & NETWORKING", 9, 12),
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_stats(raw):
    if not isinstance(raw, dict) or raw.get("mode") != "daily":
        raise ValueError("Expected daily streak data; keeping the existing snapshot.")
    if type(raw.get("totalContributions")) is not int or raw["totalContributions"] < 0:
        raise ValueError("Invalid contribution total; keeping the existing snapshot.")
    result = {"mode": "daily", "totalContributions": raw["totalContributions"]}
    first = raw.get("firstContribution")
    result["firstContribution"] = date.fromisoformat(first).isoformat() if first else None
    for key in ("currentStreak", "longestStreak"):
        streak = raw.get(key)
        if not isinstance(streak, dict) or type(streak.get("length")) is not int or streak["length"] < 0:
            raise ValueError(f"Invalid {key}; keeping the existing snapshot.")
        result[key] = {"length": streak["length"]}
        for field in ("start", "end"):
            value = streak.get(field)
            result[key][field] = date.fromisoformat(value).isoformat() if value else None
        if result[key]["start"] and result[key]["end"] and result[key]["start"] > result[key]["end"]:
            raise ValueError(f"Invalid {key} dates; keeping the existing snapshot.")
    return result


def refresh_stats(profile):
    query = urlencode({"user": profile["username"], "type": "json", "timezone": profile["timezone"]})
    source = "https://streak-stats.demolab.com/?" + query
    request = Request(source, headers={"User-Agent": "github-profile-renderer/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        raw = json.load(response)
    snapshot = validate_stats(raw)
    snapshot["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    snapshot["source"] = source
    # Validate the entire response before replacing a working snapshot.
    ASSETS.mkdir(exist_ok=True)
    temporary = ASSETS / "streak.json.tmp"
    temporary.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    temporary.replace(ASSETS / "streak.json")
    return snapshot


def char_advance(ch):
    """Conservative proportional character width in em units for system sans-serif."""
    if ch == " ":
        return 0.28
    if ch in "ilIjtfr.,;:'|!()[]":
        return 0.34
    if ch in "mwMW@%":
        return 0.84
    if ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        return 0.68
    if ch in "0123456789":
        return 0.58
    if ch in "-–—/·&":
        return 0.48
    return 0.54


def measure_sans(text, size):
    return sum(char_advance(ch) for ch in text) * size


def measure_mono(text, size):
    return len(text) * size * 0.61


def wrap_prose(paragraph, max_px, size):
    words = paragraph.split(" ")
    lines, current = [], ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if current and measure_sans(candidate, size) > max_px:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def emphasis_spans(paragraph, line, offset):
    emphasized = [False] * len(paragraph)
    for phrase in EMPHASIS_PHRASES:
        start = paragraph.find(phrase)
        if start >= 0:
            emphasized[start:start + len(phrase)] = [True] * len(phrase)
    selected = emphasized[offset:offset + len(line)]
    pieces, left = [], 0
    for i in range(1, len(line) + 1):
        if i == len(line) or selected[i] != selected[left]:
            segment = escape(line[left:i])
            if selected[left]:
                pieces.append(f'<tspan fill="{TEXT_EMPH}" font-weight="500">{segment}</tspan>')
            else:
                pieces.append(f'<tspan fill="{TEXT_BODY}">{segment}</tspan>')
            left = i
    return "".join(pieces)


def layout_pills(items, start_x, start_y, max_width, font_size=11, pad_x=16, height=24, gap_x=7, gap_y=7):
    placed = []
    x, y = start_x, start_y
    limit = start_x + max_width
    for item in items:
        width = round(measure_mono(item, font_size) + pad_x)
        if x > start_x and x + width > limit:
            x = start_x
            y += height + gap_y
        placed.append((x, y, width, height, item))
        x += width + gap_x
    total_height = (y - start_y) + height if placed else 0
    return placed, total_height


def short_date(value):
    return date.fromisoformat(value).strftime("%d %b %Y").lstrip("0") if value else "—"


def streak_range(streak):
    start, end = streak.get("start"), streak.get("end")
    if not start or not end:
        return "no streak yet"
    if start == end:
        return short_date(start)
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a.year == b.year and a.month == b.month:
        return f"{a.day}–{b.day} {b:%b %Y}"
    return f"{a:%d %b} – {b:%d %b %Y}"


def title_identity(raw):
    return " ".join(word.capitalize() for word in raw.split())


def format_timezone_badge(tz_name):
    city = tz_name.split("/")[-1].replace("_", " ").upper() if tz_name else "UTC"
    return city


def format_stack_tokens(line):
    """Dim subtle dot/slash separators while keeping technologies crisp."""
    parts = re.split(r"( · | / )", line)
    spans = []
    for part in parts:
        if not part:
            continue
        if part in (" · ", " / "):
            spans.append(f'<tspan fill="{TEXT_DIM}">{escape(part)}</tspan>')
        else:
            spans.append(f'<tspan fill="{TEXT_EMPH}">{escape(part)}</tspan>')
    return "".join(spans)


class Sheet:
    def __init__(self, width, height, static=False):
        self.width = width
        self.height = height
        self.static = static
        self.parts = []
        self.defs = [
            '<radialGradient id="top-sheen" cx="50%" cy="0%" r="65%">'
            '<stop offset="0%" stop-color="#ffffff" stop-opacity="0.045"/>'
            '<stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>'
            '</radialGradient>',
            '<pattern id="micro-grid" width="20" height="20" patternUnits="userSpaceOnUse">'
            '<circle cx="1" cy="1" r="0.85" fill="#ffffff" fill-opacity="0.045"/>'
            '</pattern>',
            f'<clipPath id="sheet-clip"><rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14"/></clipPath>',
        ]
        self.parts.append(
            f'<g clip-path="url(#sheet-clip)">'
            f'<rect width="{width}" height="{height}" fill="{CANVAS_BG}"/>'
            f'<rect width="{width}" height="{height}" fill="url(#micro-grid)"/>'
            f'<rect width="{width}" height="{min(280, height)}" fill="url(#top-sheen)"/>'
            f'</g>'
        )
        self.parts.append(
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" '
            f'fill="none" stroke="{CANVAS_BORDER}" stroke-width="1"/>'
        )
        self.parts.append(
            f'<path d="M15 1.5H{width - 15}" stroke="#ffffff" stroke-opacity="0.07" stroke-width="1"/>'
        )

    def open_card(self, x, y, w, h, name, delay=0.0):
        anim = f' class="card" style="animation-delay:{delay:.3f}s"'
        self.parts.append(
            f'<g data-card="{escape(name, quote=True)}" data-bounds="{x} {y} {w} {h}"{anim}>'
        )
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" '
            f'fill="{CARD_BG}" stroke="{CARD_BORDER}" stroke-width="1"/>'
        )
        self.parts.append(
            f'<path d="M{x + 11} {y + 1}H{x + w - 11}" stroke="#ffffff" stroke-opacity="0.055" stroke-width="1"/>'
        )

    def close_card(self):
        self.parts.append("</g>")

    def line(self, x1, y1, x2, y2, color=HAIRLINE):
        self.parts.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1"/>'
        )

    def text(self, x, y, value, color=TEXT_PRIMARY, size=13, weight=400, mono=False,
             anchor=None, tracking=None):
        if value == "":
            return
        attrs = [
            f'x="{x}"',
            f'y="{y}"',
            f'fill="{color}"',
            f'font-size="{size}"',
            f'font-weight="{weight}"',
            f'font-family="{escape(MONO if mono else SANS, quote=True)}"',
        ]
        if anchor:
            attrs.append(f'text-anchor="{anchor}"')
        if tracking:
            attrs.append(f'letter-spacing="{tracking}"')
        self.parts.append(f'<text {" ".join(attrs)}>{escape(str(value))}</text>')

    def rich_text(self, x, y, markup, size=13, mono=False):
        family = escape(MONO if mono else SANS, quote=True)
        self.parts.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-family="{family}">{markup}</text>'
        )

    def section_header(self, x, y, w, index_label, title, right_label=None):
        self.text(x, y, index_label, ACCENT, 10.5, 600, mono=True, tracking="0.08em")
        self.text(x + 22, y, title, TEXT_MUTED, 10.5, 600, mono=True, tracking="0.09em")
        if right_label:
            self.text(x + w, y, right_label, TEXT_DIM, 10.5, 400, mono=True, anchor="end")

    def pill(self, x, y, w, h, label, font_size=11, highlight=False):
        stroke = "#2d3b35" if highlight else PILL_BORDER
        fill = "#131c18" if highlight else PILL_BG
        text_color = "#d6f5e8" if highlight else "#d4d4dc"
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
        )
        self.text(
            x + w / 2,
            y + h / 2 + font_size * 0.34,
            label,
            text_color,
            font_size,
            500,
            mono=True,
            anchor="middle",
        )

    def prose(self, x, y, paragraphs, max_px, size, line_height, para_gap):
        for idx, paragraph in enumerate(paragraphs):
            lines = wrap_prose(paragraph, max_px, size)
            offset = 0
            for line in lines:
                offset = paragraph.index(line, offset)
                self.rich_text(x, y, emphasis_spans(paragraph, line, offset), size=size, mono=False)
                offset += len(line)
                y += line_height
            if idx < len(paragraphs) - 1:
                y += para_gap
        return y

    def finish(self, description):
        css = """
          .card { animation: card-in 320ms cubic-bezier(0.23, 1, 0.32, 1) both; }
          @keyframes card-in {
            from { opacity: 0; transform: translateY(6px); }
            to { opacity: 1; transform: translateY(0); }
          }
          .pulse-ring {
            transform-box: fill-box;
            transform-origin: center;
            animation: pulse 2.8s ease-in-out infinite;
          }
          @keyframes pulse {
            0%, 100% { opacity: 0.28; transform: scale(1); }
            50% { opacity: 0.08; transform: scale(1.38); }
          }
          @media (prefers-reduced-motion: reduce) {
            .card, .pulse-ring { animation: none !important; }
          }
        """
        if self.static:
            css += ".card, .pulse-ring { animation: none !important; }"
        return "\n".join([
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}" role="img" aria-labelledby="title desc">',
            '<title id="title">moezii — Systems Software Engineer</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            '<defs>' + "".join(self.defs) + '</defs>',
            f'<style>{css}</style>',
            *self.parts,
            '</svg>',
            '',
        ])


def measure_prose_height(paragraphs, max_px, size, line_height, para_gap):
    total_lines = sum(len(wrap_prose(p, max_px, size)) for p in paragraphs)
    return total_lines * line_height + max(0, len(paragraphs) - 1) * para_gap


def grouped_stack(stack_items):
    if len(stack_items) == 12:
        return [(label, stack_items[a:b]) for label, a, b in STACK_GROUPS]
    return [("TECHNOLOGIES", stack_items)]


def render_desktop(profile, stats, static=False):
    width = 900
    pad, gap = 18, 12
    inner_w = width - 2 * pad
    left_w = 532
    right_w = inner_w - left_w - gap
    right_x = pad + left_w + gap

    # 1. Measure Header Card (single balanced row of focus pills on desktop)
    focus_pills, focus_h = layout_pills(
        profile["focus"],
        start_x=pad + 20,
        start_y=0,
        max_width=inner_w - 40,
        font_size=10.5,
        pad_x=14,
        height=24,
        gap_x=6,
        gap_y=6,
    )
    header_top_h = 74
    header_h = header_top_h + 13 + focus_h + 15

    # 2. Measure Left Column Cards (Engineering + Security Research)
    prose_size = 13.2
    prose_lh = 20.5
    para_gap = 10
    left_pad_x = 20
    prose_max_px = left_w - 2 * left_pad_x - 14

    about_body_h = measure_prose_height(profile["about"], prose_max_px, prose_size, prose_lh, para_gap)
    about_h = round(48 + about_body_h + 14)

    research_body_h = measure_prose_height(profile["research"], prose_max_px, prose_size, prose_lh, para_gap)
    tool_pills, tools_h = layout_pills(
        profile["research_tools"],
        start_x=pad + left_pad_x,
        start_y=0,
        max_width=left_w - 2 * left_pad_x,
        font_size=10.8,
        pad_x=14,
        height=24,
        gap_x=6,
        gap_y=6,
    )
    research_h = round(48 + research_body_h + 18 + tools_h + 18)

    # 3. Measure Right Column Card (Stack) and align bottom edges cleanly
    groups = grouped_stack(profile["stack"])
    stack_natural_h = (
        50
        + len(groups) * 20
        + len(profile["stack"]) * 24
        + max(0, len(groups) - 1) * 20
        + 18
    )
    left_total_h = about_h + gap + research_h
    main_h = round(max(left_total_h, stack_natural_h))
    if main_h > left_total_h:
        research_h += main_h - left_total_h
    stack_h = main_h

    # 4. Activity Bar
    activity_h = 112
    main_y = pad + header_h + gap
    activity_y = main_y + main_h + gap
    height = round(activity_y + activity_h + pad)

    sheet = Sheet(width, height, static=static)

    # --- Card 0: Hero Header ---
    sheet.open_card(pad, pad, inner_w, header_h, "header", delay=0.0)
    dot_x, dot_y = pad + 24, pad + 24
    sheet.parts.append(f'<circle class="pulse-ring" cx="{dot_x}" cy="{dot_y}" r="6.5" fill="{ACCENT}" opacity="0.22"/>')
    sheet.parts.append(f'<circle cx="{dot_x}" cy="{dot_y}" r="3.1" fill="{ACCENT}"/>')
    sheet.text(dot_x + 12, dot_y + 4, f'@{profile["username"]}', TEXT_BODY, 11.5, 500, mono=True)
    sheet.text(
        pad + inner_w - 20,
        dot_y + 4,
        f'ACTIVE  ·  {format_timezone_badge(profile.get("timezone", ""))}',
        TEXT_MUTED,
        10.5,
        500,
        mono=True,
        anchor="end",
        tracking="0.08em",
    )
    sheet.text(
        pad + 20,
        pad + 58,
        title_identity(profile["identity"]),
        TEXT_PRIMARY,
        22.5,
        600,
        mono=False,
        tracking="-0.025em",
    )
    sheet.text(
        pad + inner_w - 20,
        pad + 56,
        "BACKEND  ·  CLOUD  ·  MOBILE  ·  SECURITY",
        TEXT_MUTED,
        10.5,
        500,
        mono=True,
        anchor="end",
        tracking="0.08em",
    )
    divider_y = pad + header_top_h
    sheet.line(pad + 20, divider_y, pad + inner_w - 20, divider_y)
    pills_top_y = divider_y + 13
    for px, py, pw, ph, label in focus_pills:
        sheet.pill(px, pills_top_y + py, pw, ph, label, font_size=10.5)
    sheet.close_card()

    # --- Card 1: Engineering Overview ---
    sheet.open_card(pad, main_y, left_w, about_h, "engineering", delay=0.05)
    sheet.section_header(
        pad + left_pad_x,
        main_y + 26,
        left_w - 2 * left_pad_x,
        "01",
        "ENGINEERING",
        "systems · protocols · runtime",
    )
    sheet.line(pad + left_pad_x, main_y + 36, pad + left_w - left_pad_x, main_y + 36)
    sheet.prose(
        pad + left_pad_x,
        main_y + 58,
        profile["about"],
        prose_max_px,
        prose_size,
        prose_lh,
        para_gap,
    )
    sheet.close_card()

    # --- Card 2: Security Research ---
    research_y = main_y + about_h + gap
    sheet.open_card(pad, research_y, left_w, research_h, "research", delay=0.10)
    sheet.section_header(
        pad + left_pad_x,
        research_y + 26,
        left_w - 2 * left_pad_x,
        "02",
        "SECURITY RESEARCH",
        "internals · cloud · supply chain",
    )
    sheet.line(pad + left_pad_x, research_y + 36, pad + left_w - left_pad_x, research_y + 36)
    end_y = sheet.prose(
        pad + left_pad_x,
        research_y + 58,
        profile["research"],
        prose_max_px,
        prose_size,
        prose_lh,
        para_gap,
    )
    tools_div_y = research_y + research_h - tools_h - 28
    tools_div_y = max(tools_div_y, end_y - 2)
    sheet.line(pad + left_pad_x, tools_div_y, pad + left_w - left_pad_x, tools_div_y)
    tools_top_y = tools_div_y + 12
    for px, py, pw, ph, label in tool_pills:
        sheet.pill(px, tools_top_y + py, pw, ph, label, font_size=11)
    sheet.close_card()

    # --- Card 3: Core Stack ---
    sheet.open_card(right_x, main_y, right_w, stack_h, "stack", delay=0.08)
    sx = right_x + 20
    sw = right_w - 40
    sheet.section_header(sx, main_y + 26, sw, "03", "CORE STACK", f'{len(profile["stack"])} layers')
    sheet.line(sx, main_y + 36, sx + sw, main_y + 36)

    # Distribute vertical slack evenly so each hairline sits centered between stack groups.
    extra_space = max(0, stack_h - stack_natural_h)
    group_gap = 20 + (extra_space / max(1, len(groups) - 1)) if len(groups) > 1 else 20
    row_step = 24
    cy = main_y + 58
    for g_idx, (group_title, items) in enumerate(groups):
        sheet.text(sx, cy, group_title, TEXT_MUTED, 9.8, 600, mono=True, tracking="0.09em")
        cy += 20
        for item in items:
            sheet.parts.append(
                f'<rect x="{sx}" y="{cy - 7}" width="3" height="3" rx="1" fill="{TEXT_DIM}"/>'
            )
            sheet.rich_text(sx + 11, cy, format_stack_tokens(item), size=12, mono=True)
            cy += row_step
        if g_idx < len(groups) - 1:
            last_baseline = cy - row_step
            next_label_y = last_baseline + 12 + group_gap
            div_y = round((last_baseline + 4 + next_label_y - 9) / 2, 1)
            sheet.line(sx, div_y, sx + sw, div_y)
            cy = next_label_y
    sheet.close_card()

    # --- Card 4: Activity Strip ---
    sheet.open_card(pad, activity_y, inner_w, activity_h, "activity", delay=0.14)
    fetched = datetime.fromisoformat(stats["fetched_at"]).date()
    sheet.section_header(
        pad + 20,
        activity_y + 24,
        inner_w - 40,
        "04",
        "ACTIVITY",
        f"github · updated {fetched:%d %b %Y}",
    )
    sheet.line(pad + 20, activity_y + 35, pad + inner_w - 20, activity_y + 35)

    current, longest = stats["currentStreak"], stats["longestStreak"]
    first_contribution = stats.get("firstContribution")
    total_range = "since " + short_date(first_contribution) if first_contribution else "all time"
    metrics = [
        ("CONTRIBUTIONS", f'{stats["totalContributions"]:,}', "total", total_range, False),
        (
            "CURRENT STREAK",
            str(current["length"]),
            "day" if current["length"] == 1 else "days",
            streak_range(current),
            current["length"] > 0,
        ),
        (
            "LONGEST STREAK",
            str(longest["length"]),
            "day" if longest["length"] == 1 else "days",
            streak_range(longest),
            False,
        ),
    ]
    cell_w = inner_w / 3
    for idx, (label, number, unit, date_range, accent) in enumerate(metrics):
        cx = pad + idx * cell_w
        if idx > 0:
            sheet.line(cx, activity_y + 46, cx, activity_y + activity_h - 14)
        inner_left = cx + 22
        inner_right = cx + cell_w - 22
        sheet.text(inner_left, activity_y + 58, label, TEXT_MUTED, 10, 600, mono=True, tracking="0.08em")
        sheet.text(inner_right, activity_y + 58, date_range, TEXT_DIM, 10.5, 400, mono=True, anchor="end")
        num_color = ACCENT if accent else TEXT_PRIMARY
        sheet.text(inner_left, activity_y + 94, number, num_color, 26, 600, mono=True)
        unit_x = inner_left + measure_mono(number, 26) + 8
        sheet.text(unit_x, activity_y + 92, unit, TEXT_MUTED, 12, 400, mono=True)
    sheet.close_card()

    return sheet.finish(accessible_text(profile, stats))


def render_mobile(profile, stats, static=False):
    width = 380
    pad, gap = 12, 10
    inner_w = width - 2 * pad
    card_pad = 16
    content_w = inner_w - 2 * card_pad

    # 1. Header
    focus_pills, focus_h = layout_pills(
        profile["focus"],
        start_x=pad + card_pad,
        start_y=0,
        max_width=content_w,
        font_size=10.5,
        pad_x=14,
        height=23,
        gap_x=6,
        gap_y=6,
    )
    header_top_h = 98
    header_h = header_top_h + 12 + focus_h + 14

    # 2. Engineering
    prose_size = 13
    prose_lh = 20
    para_gap = 9
    prose_max_px = content_w - 10

    about_body_h = measure_prose_height(profile["about"], prose_max_px, prose_size, prose_lh, para_gap)
    about_h = 46 + about_body_h + 12

    # 3. Security Research
    research_body_h = measure_prose_height(profile["research"], prose_max_px, prose_size, prose_lh, para_gap)
    tool_pills, tools_h = layout_pills(
        profile["research_tools"],
        start_x=pad + card_pad,
        start_y=0,
        max_width=content_w,
        font_size=10.5,
        pad_x=13,
        height=23,
        gap_x=6,
        gap_y=6,
    )
    research_h = 46 + research_body_h + 16 + tools_h + 16

    # 4. Stack
    groups = grouped_stack(profile["stack"])
    stack_h = 46 + len(groups) * 19 + len(profile["stack"]) * 22 + max(0, len(groups) - 1) * 16 + 14

    # 5. Activity
    activity_h = 204

    y_header = pad
    y_about = y_header + header_h + gap
    y_research = y_about + about_h + gap
    y_stack = y_research + research_h + gap
    y_activity = y_stack + stack_h + gap
    height = round(y_activity + activity_h + pad)

    sheet = Sheet(width, height, static=static)

    # --- Header ---
    sheet.open_card(pad, y_header, inner_w, header_h, "header", delay=0.0)
    dot_x, dot_y = pad + card_pad + 4, y_header + 24
    sheet.parts.append(f'<circle class="pulse-ring" cx="{dot_x}" cy="{dot_y}" r="6" fill="{ACCENT}" opacity="0.22"/>')
    sheet.parts.append(f'<circle cx="{dot_x}" cy="{dot_y}" r="2.9" fill="{ACCENT}"/>')
    sheet.text(dot_x + 11, dot_y + 3.8, f'@{profile["username"]}', TEXT_BODY, 11, 500, mono=True)
    sheet.text(
        pad + inner_w - card_pad,
        dot_y + 3.8,
        format_timezone_badge(profile.get("timezone", "")),
        TEXT_MUTED,
        10,
        500,
        mono=True,
        anchor="end",
        tracking="0.08em",
    )
    sheet.text(
        pad + card_pad,
        y_header + 56,
        title_identity(profile["identity"]),
        TEXT_PRIMARY,
        19.5,
        600,
        mono=False,
        tracking="-0.02em",
    )
    sheet.text(
        pad + card_pad,
        y_header + 77,
        "Backend · Cloud · Mobile · Security",
        TEXT_MUTED,
        12.5,
        400,
        mono=False,
    )
    div_y = y_header + header_top_h
    sheet.line(pad + card_pad, div_y, pad + inner_w - card_pad, div_y)
    pills_top_y = div_y + 12
    for px, py, pw, ph, label in focus_pills:
        sheet.pill(px, pills_top_y + py, pw, ph, label, font_size=10.5)
    sheet.close_card()

    # --- Engineering ---
    sheet.open_card(pad, y_about, inner_w, about_h, "engineering", delay=0.05)
    sheet.section_header(pad + card_pad, y_about + 24, content_w, "01", "ENGINEERING")
    sheet.line(pad + card_pad, y_about + 34, pad + inner_w - card_pad, y_about + 34)
    sheet.prose(pad + card_pad, y_about + 54, profile["about"], prose_max_px, prose_size, prose_lh, para_gap)
    sheet.close_card()

    # --- Research ---
    sheet.open_card(pad, y_research, inner_w, research_h, "research", delay=0.10)
    sheet.section_header(pad + card_pad, y_research + 24, content_w, "02", "SECURITY RESEARCH")
    sheet.line(pad + card_pad, y_research + 34, pad + inner_w - card_pad, y_research + 34)
    end_y = sheet.prose(pad + card_pad, y_research + 54, profile["research"], prose_max_px, prose_size, prose_lh, para_gap)
    tools_div_y = end_y - 2
    sheet.line(pad + card_pad, tools_div_y, pad + inner_w - card_pad, tools_div_y)
    tools_top_y = tools_div_y + 11
    for px, py, pw, ph, label in tool_pills:
        sheet.pill(px, tools_top_y + py, pw, ph, label, font_size=10.5)
    sheet.close_card()

    # --- Stack ---
    sheet.open_card(pad, y_stack, inner_w, stack_h, "stack", delay=0.14)
    sheet.section_header(pad + card_pad, y_stack + 24, content_w, "03", "CORE STACK", f'{len(profile["stack"])} layers')
    sheet.line(pad + card_pad, y_stack + 34, pad + inner_w - card_pad, y_stack + 34)
    cy = y_stack + 54
    for g_idx, (group_title, items) in enumerate(groups):
        sheet.text(pad + card_pad, cy, group_title, TEXT_MUTED, 9.5, 600, mono=True, tracking="0.08em")
        cy += 19
        for item in items:
            sheet.parts.append(
                f'<rect x="{pad + card_pad}" y="{cy - 6.5}" width="3" height="3" rx="1" fill="{TEXT_DIM}"/>'
            )
            sheet.rich_text(pad + card_pad + 10, cy, format_stack_tokens(item), size=11.5, mono=True)
            cy += 22
        if g_idx < len(groups) - 1:
            last_baseline = cy - 22
            next_label_y = last_baseline + 30
            div_y = round((last_baseline + 4 + next_label_y - 9) / 2, 1)
            sheet.line(pad + card_pad, div_y, pad + inner_w - card_pad, div_y)
            cy = next_label_y
    sheet.close_card()

    # --- Activity ---
    sheet.open_card(pad, y_activity, inner_w, activity_h, "activity", delay=0.18)
    fetched = datetime.fromisoformat(stats["fetched_at"]).date()
    sheet.section_header(
        pad + card_pad,
        y_activity + 24,
        content_w,
        "04",
        "ACTIVITY",
        f"updated {fetched:%d %b %Y}",
    )
    sheet.line(pad + card_pad, y_activity + 34, pad + inner_w - card_pad, y_activity + 34)

    current, longest = stats["currentStreak"], stats["longestStreak"]
    first_contribution = stats.get("firstContribution")
    total_range = "since " + short_date(first_contribution) if first_contribution else "all time"
    rows = [
        ("CONTRIBUTIONS", f'{stats["totalContributions"]:,}', "total", total_range, False),
        (
            "CURRENT STREAK",
            str(current["length"]),
            "day" if current["length"] == 1 else "days",
            streak_range(current),
            current["length"] > 0,
        ),
        (
            "LONGEST STREAK",
            str(longest["length"]),
            "day" if longest["length"] == 1 else "days",
            streak_range(longest),
            False,
        ),
    ]
    for idx, (label, number, unit, date_range, accent) in enumerate(rows):
        ry = y_activity + 56 + idx * 52
        if idx > 0:
            sheet.line(pad + card_pad, ry - 18, pad + inner_w - card_pad, ry - 18)
        num_color = ACCENT if accent else TEXT_PRIMARY
        sheet.text(pad + card_pad, ry + 14, number, num_color, 22, 600, mono=True)
        sheet.text(pad + card_pad + 96, ry + 2, label, TEXT_MUTED, 10, 600, mono=True, tracking="0.08em")
        sheet.text(pad + card_pad + 96, ry + 18, f"{unit} · {date_range}", TEXT_DIM, 10.8, 400, mono=True)
    sheet.close_card()

    return sheet.finish(accessible_text(profile, stats))


def render(profile, stats, mobile=False, static=False):
    if mobile:
        return render_mobile(profile, stats, static=static)
    return render_desktop(profile, stats, static=static)


def accessible_text(profile, stats):
    return (
        " ".join(profile["about"])
        + " Research interests: "
        + " ".join(profile["research"])
        + " Tools: "
        + ", ".join(profile["research_tools"])
        + ". Stack: "
        + "; ".join(line for line in profile["stack"] if line)
        + ". "
        + f'{stats["totalContributions"]:,} contributions, current streak {stats["currentStreak"]["length"]} days, '
        + f'longest streak {stats["longestStreak"]["length"]} days.'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-streaks", action="store_true")
    args = parser.parse_args()
    profile = read_json(ROOT / "profile.json")
    if not re.fullmatch(r"[A-Za-z0-9-]+", profile["username"]):
        raise ValueError("Invalid GitHub username")
    stats = refresh_stats(profile) if args.refresh_streaks else read_json(ASSETS / "streak.json")
    validate_stats(stats)
    datetime.fromisoformat(stats["fetched_at"])
    ASSETS.mkdir(exist_ok=True)
    for mobile in (False, True):
        for static in (False, True):
            suffix = ("-mobile" if mobile else "") + ("-static" if static else "")
            destination = ASSETS / f"terminal{suffix}.svg"
            destination.write_text(render(profile, stats, mobile, static), encoding="utf-8", newline="\n")
            print(f"Wrote {destination.name}")
    alt = escape(accessible_text(profile, stats), quote=True)
    readme = f'''<picture>
  <source media="(prefers-reduced-motion: reduce) and (max-width: 600px)" srcset="./assets/terminal-mobile-static.svg" />
  <source media="(prefers-reduced-motion: reduce)" srcset="./assets/terminal-static.svg" />
  <source media="(max-width: 600px)" srcset="./assets/terminal-mobile.svg" />
  <img src="./assets/terminal.svg" width="100%" alt="{alt}" />
</picture>
'''
    (ROOT / "README.md").write_text(readme, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
