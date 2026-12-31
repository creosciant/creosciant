#!/usr/bin/env python3
"""Generate the profile widgets and SVGs in the Nullscapes Lavender theme.

The GitHub Actions workflow supplies GITHUB_TOKEN and PROFILE_USERNAME.
Generated files are written to assets/widgets/ and committed by the workflow.
"""

import base64
import json
import math
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from html import escape
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

TOKEN = os.environ["GITHUB_TOKEN"]

LOGIN = (
    os.environ.get("PROFILE_USERNAME")
    or os.environ.get("GITHUB_REPOSITORY", "").split("/")[0]
)
if not LOGIN:
    raise SystemExit("Set PROFILE_USERNAME or run inside GitHub Actions")

DISPLAY_NAME = os.environ.get("PROFILE_NAME", LOGIN)

OUT = Path("assets/widgets")
OUT.mkdir(parents=True, exist_ok=True)

# Nullscapes Lavender palette, taken from the NixOS rice.
PALETTE = {
    "bg": "#141B29",      # lighter card background (popup color)
    "border": "#1B2437",
    "fg": "#DCD4FF",
    "dim": "#6E6A8A",
    "accent": "#678FE4",
    "lav": "#A8B7FF",
    "purple": "#AB66CC",
    "violet": "#C77DFF",
    "pink": "#E3A9D9",
    "cyan": "#82B8E8",
    "yellow": "#E0AF68",
    "red": "#FD4663",
    "area": "#443A6E",
}

FONT = "'JetBrains Mono','Fira Code',ui-monospace,SFMono-Regular,Menlo,monospace"

SKILLICONS_URL = (
    "https://skillicons.dev/icons?i=nix,linux,py,c,cpp,pytorch,git,bash,neovim,docker"
)

HOBBIES_BADGES = [
    "https://img.shields.io/badge/-nixos-678FE4?style=flat-square&logo=nixos&logoColor=E8EDFF",
    "https://img.shields.io/badge/-linux-82B8E8?style=flat-square&logo=linux&logoColor=080B16",
    "https://img.shields.io/badge/-breaking%20ai%20systems-AB66CC?style=flat-square&logo=huggingface&logoColor=E8EDFF",
    "https://img.shields.io/badge/-fighting%20python%20libraries-E3A9D9?style=flat-square&logo=python&logoColor=080B16",
    "https://img.shields.io/badge/-astrophysics-E0AF68?style=flat-square&logo=nasa&logoColor=080B16",
]

# ---------------------------------------------------------------------------
# GitHub GraphQL API
# ---------------------------------------------------------------------------


def gql(query, variables):
    """Send one GraphQL request and return the data payload."""
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "profile-widgets",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise RuntimeError(f"GitHub API error {error.code}: {detail}") from error

    if payload.get("errors"):
        raise RuntimeError(payload["errors"])

    return payload["data"]


def fetch_contributions():
    """Return a sorted list of (date, contribution_count) tuples."""
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """

    data = gql(query, {"login": LOGIN})
    user = data.get("user")
    if not user:
        raise RuntimeError(f"GitHub user not found: {LOGIN}")

    days = []
    calendar = user["contributionsCollection"]["contributionCalendar"]

    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            day_date = datetime.strptime(day["date"], "%Y-%m-%d").date()
            days.append((day_date, int(day["contributionCount"])))

    days.sort()
    return days


def fetch_languages():
    """Return (language_name, bytes) pairs sorted from largest to smallest."""
    query = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        repositories(
          first: 100
          after: $cursor
          ownerAffiliations: OWNER
          isFork: false
        ) {
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                }
              }
            }
          }
        }
      }
    }
    """

    totals = {}
    cursor = None

    while True:
        data = gql(query, {"login": LOGIN, "cursor": cursor})
        user = data.get("user")
        if not user:
            raise RuntimeError(f"GitHub user not found: {LOGIN}")

        repositories = user["repositories"]
        for repository in repositories["nodes"]:
            for edge in repository["languages"]["edges"]:
                language = edge["node"]["name"]
                totals[language] = totals.get(language, 0) + int(edge["size"])

        if not repositories["pageInfo"]["hasNextPage"]:
            break

        cursor = repositories["pageInfo"]["endCursor"]

    return sorted(totals.items(), key=lambda item: item[1], reverse=True)


# ---------------------------------------------------------------------------
# Date helpers and streak calculation
# ---------------------------------------------------------------------------


def format_full_date(day):
    return f"{day.strftime('%b')} {day.day}, {day.year}"


def format_short_date(day):
    return f"{day.strftime('%b')} {day.day}"


def format_date_range(start, end):
    if not start or not end:
        return "No streak yet"

    if start == end:
        return format_short_date(start)

    if start.year == end.year:
        return f"{format_short_date(start)} - {format_short_date(end)}"

    return f"{format_full_date(start)} - {format_full_date(end)}"


def compute_streaks(days):
    """Calculate totals, current streak, and longest streak."""
    counts = dict(days)
    dates = [day for day, _ in days]
    total = sum(counts.values())

    longest = 0
    longest_start = None
    longest_end = None
    run_length = 0
    run_start = None

    for day in dates:
        if counts[day] > 0:
            if run_length == 0:
                run_start = day
            run_length += 1

            if run_length > longest:
                longest = run_length
                longest_start = run_start
                longest_end = day
        else:
            run_length = 0

    # A streak still counts if today has no contribution yet but yesterday did.
    current_end = dates[-1]
    if (
        counts[current_end] == 0
        and len(dates) > 1
        and counts[dates[-2]] > 0
    ):
        current_end = dates[-2]

    current = 0
    current_start = None

    if counts.get(current_end, 0) > 0:
        index = dates.index(current_end)
        while index >= 0 and counts[dates[index]] > 0:
            current += 1
            current_start = dates[index]
            index -= 1

    return {
        "total": total,
        "first_date": dates[0],
        "last_date": dates[-1],
        "current": current,
        "current_start": current_start,
        "current_end": current_end,
        "longest": longest,
        "longest_start": longest_start,
        "longest_end": longest_end,
    }


# ---------------------------------------------------------------------------
# SVG widgets
# ---------------------------------------------------------------------------


# Official NixOS logo path (Simple Icons, 24x24 viewBox).
NIXOS_ICON_PATH = (
    "M7.352 1.592l-1.364.002L5.32 2.75l1.557 2.713-3.137-.008-1.32 2.34H14.11"
    "l-1.353-2.332-3.192-.006-2.214-3.865zm6.175 0l-2.687.025 5.846 10.127 "
    "1.341-2.34-1.59-2.765 2.24-3.85-.683-1.182h-1.336l-1.57 2.705-1.56-2.72z"
    "m6.887 4.195l-5.846 10.125 2.696-.008 1.601-2.76 4.453.016.682-1.183"
    "-.666-1.157-3.13-.008L21.778 8.1l-1.365-2.313zM9.432 8.086l-2.696.008"
    "-1.601 2.76-4.453-.016L0 12.02l.666 1.157 3.13.008-1.575 2.71 1.365 2.315"
    "L9.432 8.086zM7.33 12.25l-.006.01-.002-.004-1.342 2.34 1.59 2.765-2.24 3.85"
    ".684 1.182H7.35l.004-.006h.001l1.567-2.698 1.558 2.72 2.688-.026-.004-.006"
    "h.01L7.33 12.25zm2.55 3.93l1.354 2.332 3.192.006 2.215 3.865 1.363-.002"
    ".668-1.156-1.557-2.713 3.137.008 1.32-2.34H9.881Z"
)


def reveal_values(text_length, character_width):
    """Return discrete clip widths for a character-by-character reveal."""
    return ";".join(
        str(index * character_width) for index in range(text_length + 1)
    )


def cursor_position_values(start_x, text_length, character_width):
    """Return discrete cursor X positions matching a typed reveal."""
    return ";".join(
        f"{start_x + index * character_width:.1f}"
        for index in range(text_length + 1)
    )


def gradient_defs(gradient_id):
    """Return the blue to purple to pink text gradient."""
    return f"""    <linearGradient id="{gradient_id}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{PALETTE["accent"]}"/>
      <stop offset="55%" stop-color="{PALETTE["purple"]}"/>
      <stop offset="100%" stop-color="{PALETTE["pink"]}"/>
    </linearGradient>"""


def cursor_css(class_name, blink_delay):
    """Return CSS for a cursor that blinks after the typing finishes."""
    return f"""  <style>
    .{class_name} {{
      animation: blink 1.1s step-end {blink_delay:.2f}s infinite;
    }}

    @keyframes blink {{
      0%, 50% {{ opacity: 1; }}
      50.01%, 100% {{ opacity: 0; }}
    }}
  </style>"""


def render_header():
    """Write the terminal header with the tagline command inside it."""
    width = 720
    height = 168

    # Main command: sudo -iu <name>
    main_font_size = 42
    main_char_width = round(main_font_size * 0.6, 1)
    command_prefix = "sudo -iu"
    name = escape(DISPLAY_NAME)

    prefix_width = len(command_prefix) * main_char_width
    name_width = len(DISPLAY_NAME) * main_char_width

    icon_x = 22
    prompt_x = 66
    text_x = 98
    name_x = text_x + prefix_width + main_char_width

    name_typing_duration = max(0.6, len(DISPLAY_NAME) * 0.1)

    # Lower command: creo@nixos: echo "i use nixos btw"
    tag_prefix = 'creo@nixos: echo "'
    tag_phrase = "i use nixos btw"
    tag_suffix = '"'
    tag_font_size = 15
    tag_char_width = 9

    tag_prefix_width = len(tag_prefix) * tag_char_width
    tag_phrase_width = len(tag_phrase) * tag_char_width
    tag_suffix_width = len(tag_suffix) * tag_char_width

    tag_text_x = 24
    tag_phrase_x = tag_text_x + tag_prefix_width
    tag_phrase_end = tag_phrase_x + tag_phrase_width
    tag_suffix_x = tag_phrase_end + 8

    tag_typing_duration = max(0.8, len(tag_phrase) * 0.1)
    tag_blink_delay = 0.25 + tag_typing_duration + 0.15
    header_blink_delay = 0.25 + name_typing_duration + 0.15

    main_label = escape(f"{command_prefix} {DISPLAY_NAME}")
    tag_label = escape(f"{tag_prefix}{tag_phrase}{tag_suffix}")

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{main_label}; {tag_label}">
{cursor_css("header-cursor", header_blink_delay)}
{cursor_css("tagline-cursor", tag_blink_delay)}
  <defs>
{gradient_defs("nameGradient")}
    <clipPath id="nameReveal">
      <rect x="{name_x:.1f}" y="54" width="0" height="44">
        <animate
          attributeName="width"
          values="{reveal_values(len(DISPLAY_NAME), main_char_width)}"
          calcMode="discrete"
          dur="{name_typing_duration:.1f}s"
          begin="0.25s"
          fill="freeze"
        />
      </rect>
    </clipPath>
    <clipPath id="taglineReveal">
      <rect x="{tag_phrase_x:.1f}" y="132" width="0" height="21">
        <animate
          attributeName="width"
          values="{reveal_values(len(tag_phrase), tag_char_width)}"
          calcMode="discrete"
          dur="{tag_typing_duration:.1f}s"
          begin="0.25s"
          fill="freeze"
        />
      </rect>
    </clipPath>
  </defs>

  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="{PALETTE["bg"]}" stroke="{PALETTE["border"]}" stroke-width="2"/>

  <!-- Window controls -->
  <circle cx="26" cy="23" r="4" fill="{PALETTE["red"]}"/>
  <circle cx="42" cy="23" r="4" fill="{PALETTE["yellow"]}"/>
  <circle cx="58" cy="23" r="4" fill="{PALETTE["cyan"]}"/>
  <line x1="16" y1="40" x2="{width - 16}" y2="40" stroke="{PALETTE["border"]}" stroke-width="1.5"/>

  <!-- Main command row -->
  <g transform="translate({icon_x} 61) scale(1.25)">
    <path d="{NIXOS_ICON_PATH}" fill="{PALETTE["lav"]}"/>
  </g>
  <path d="M{prompt_x} 61 L{prompt_x + 14} 75 L{prompt_x} 89" fill="none" stroke="{PALETTE["accent"]}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="{text_x}" y="88" font-family="{FONT}" font-size="{main_font_size}" font-weight="700" fill="{PALETTE["fg"]}" textLength="{prefix_width:.1f}" lengthAdjust="spacing">{command_prefix}</text>
  <text x="{name_x:.1f}" y="88" clip-path="url(#nameReveal)" font-family="{FONT}" font-size="{main_font_size}" font-weight="700" fill="url(#nameGradient)" textLength="{name_width:.1f}" lengthAdjust="spacing">{name}</text>
  <rect class="header-cursor" x="{name_x:.1f}" y="56" width="3" height="36" rx="1.5" fill="{PALETTE["accent"]}">
    <animate
      attributeName="x"
      values="{cursor_position_values(name_x, len(DISPLAY_NAME), main_char_width)}"
      calcMode="discrete"
      dur="{name_typing_duration:.1f}s"
      begin="0.25s"
      fill="freeze"
    />
  </rect>

  <!-- Faint separator inside the terminal -->
  <line x1="24" y1="116" x2="{width - 24}" y2="116" stroke="{PALETTE["border"]}" stroke-width="1.5" stroke-linecap="round" opacity="0.8"/>

  <!-- Tagline command row -->
  <text x="{tag_text_x}" y="148" font-family="{FONT}" font-size="{tag_font_size}" fill="{PALETTE["fg"]}" textLength="{tag_prefix_width}" lengthAdjust="spacing">{escape(tag_prefix)}</text>
  <text x="{tag_phrase_x:.1f}" y="148" clip-path="url(#taglineReveal)" font-family="{FONT}" font-size="{tag_font_size}" fill="url(#nameGradient)" textLength="{tag_phrase_width}" lengthAdjust="spacing">{tag_phrase}</text>
  <text x="{tag_suffix_x:.1f}" y="148" font-family="{FONT}" font-size="{tag_font_size}" fill="{PALETTE["fg"]}" textLength="{tag_suffix_width}" lengthAdjust="spacing">{escape(tag_suffix)}</text>
  <rect class="tagline-cursor" x="{tag_phrase_x:.1f}" y="133" width="2.5" height="20" rx="1.25" fill="{PALETTE["accent"]}">
    <animate
      attributeName="x"
      values="{cursor_position_values(tag_phrase_x, len(tag_phrase), tag_char_width)}"
      calcMode="discrete"
      dur="{tag_typing_duration:.1f}s"
      begin="0.25s"
      fill="freeze"
    />
  </rect>
</svg>
"""

    (OUT / "header.svg").write_text(svg, encoding="utf-8")


def fetch_remote_svg(url):
    """Download a public SVG used inside a generated card."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "profile-widgets"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise RuntimeError(
            f"Asset download failed ({error.code}) for {url}: {detail}"
        ) from error


def read_local_svg(path):
    """Read a local SVG asset from the repository."""
    return Path(path).read_bytes()


def svg_size(data):
    """Read width and height attributes from an SVG document."""
    text = data.decode("utf-8", errors="replace")
    width_match = re.search(r'\bwidth="([0-9.]+)', text)
    height_match = re.search(r'\bheight="([0-9.]+)', text)
    if not width_match or not height_match:
        raise RuntimeError("SVG asset is missing width or height attributes")
    return float(width_match.group(1)), float(height_match.group(1))


def replace_embedded_data_images(markup, id_prefix):
    """Inline any <image href="data:image/svg+xml;base64,..."> elements."""
    pattern = re.compile(
        r'<image\b([^>]*?)\bhref="data:image/svg\+xml;base64,([^"]+)"([^>]*?)/>',
        flags=re.DOTALL,
    )

    def replace(match):
        attributes = match.group(1) + match.group(3)

        def number(name, default):
            found = re.search(rf'\b{name}="([0-9.]+)', attributes)
            return float(found.group(1)) if found else default

        x = number("x", 0)
        y = number("y", 0)
        width = number("width", 16)
        height = number("height", 16)
        logo = base64.b64decode(match.group(2))

        return inline_svg(
            logo,
            x=x,
            y=y,
            width=width,
            height=height,
            id_prefix=f"{id_prefix}image_",
        )

    return pattern.sub(replace, markup)


def inline_svg(data, x, y, width, height, id_prefix):
    """Inline an SVG document as a nested, ID-prefixed SVG element."""
    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"<\?xml[^>]*\?>", "", text)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)

    # Remove editor-only metadata and namespaced attributes that would be
    # invalid once the asset is nested inside our SVG.
    text = re.sub(
        r"<(?:sodipodi|inkscape):namedview\b.*?(?:/>|</(?:sodipodi|inkscape):namedview>)",
        "",
        text,
        flags=re.DOTALL,
    )
    text = re.sub(r"<metadata\b.*?</metadata>", "", text, flags=re.DOTALL)
    text = re.sub(
        r'\s+(?:inkscape|sodipodi|rdf|cc|dc):[\w.-]+="[^"]*"',
        "",
        text,
    )
    text = text.replace("xlink:href=", "href=")

    opening = re.search(r"<svg\b([^>]*)>", text, flags=re.DOTALL | re.IGNORECASE)
    if not opening:
        raise RuntimeError("SVG asset has no root <svg> element")

    attributes = opening.group(1)
    view_box_match = re.search(
        r'viewBox="([^"]+)"', attributes, flags=re.IGNORECASE
    )
    if view_box_match:
        view_box = view_box_match.group(1)
    else:
        asset_width, asset_height = svg_size(data)
        view_box = f"0 0 {asset_width:g} {asset_height:g}"

    closing_index = text.rfind("</svg>")
    inner = text[opening.end():closing_index].strip()

    inner = re.sub(
        r'\bid="([^"]+)"',
        lambda match: f'id="{id_prefix}{match.group(1)}"',
        inner,
    )
    inner = re.sub(
        r"url\(#([^)]+)\)",
        lambda match: f"url(#{id_prefix}{match.group(1)})",
        inner,
    )
    inner = re.sub(
        r'href="#([^"]+)"',
        lambda match: f'href="#{id_prefix}{match.group(1)}"',
        inner,
    )
    inner = replace_embedded_data_images(inner, id_prefix)

    return (
        f'<svg x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" '
        f'height="{height:.1f}" viewBox="{view_box}" '
        f'preserveAspectRatio="xMidYMid meet">\n'
        f"{inner}\n"
        f"</svg>"
    )


def section_card_svg(filename, keyword, content_height, content_markup):
    """Write a terminal card with a command row and content inside it."""
    width = 720
    height = 78 + content_height + 14
    font_size = 15
    character_width = 9

    prefix = 'creo@nixos: echo "'
    suffix = '"'

    prefix_width = len(prefix) * character_width
    keyword_width = len(keyword) * character_width
    suffix_width = len(suffix) * character_width

    text_x = 24
    keyword_x = text_x + prefix_width
    keyword_end = keyword_x + keyword_width
    suffix_x = keyword_end + 8

    typing_duration = max(0.6, len(keyword) * 0.12 + 0.3)
    blink_delay = 0.25 + typing_duration + 0.15
    full_label = escape(f"{prefix}{keyword}{suffix}")

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height:.0f}" viewBox="0 0 {width} {height:.0f}" role="img" aria-label="{full_label}">
{cursor_css("section-cursor", blink_delay)}
  <defs>
{gradient_defs("keywordGradient")}
    <clipPath id="reveal">
      <rect x="{keyword_x:.1f}" y="33" width="0" height="21">
        <animate
          attributeName="width"
          values="{reveal_values(len(keyword), character_width)}"
          calcMode="discrete"
          dur="{typing_duration:.1f}s"
          begin="0.25s"
          fill="freeze"
        />
      </rect>
    </clipPath>
  </defs>

  <rect x="1" y="1" width="{width - 2}" height="{height - 2:.0f}" rx="16" fill="{PALETTE["bg"]}" stroke="{PALETTE["border"]}" stroke-width="2"/>

  <circle cx="18" cy="15" r="3" fill="{PALETTE["red"]}"/>
  <circle cx="32" cy="15" r="3" fill="{PALETTE["yellow"]}"/>
  <circle cx="46" cy="15" r="3" fill="{PALETTE["cyan"]}"/>
  <line x1="12" y1="28" x2="{width - 12}" y2="28" stroke="{PALETTE["border"]}" stroke-width="1.5"/>

  <text x="{text_x}" y="48" font-family="{FONT}" font-size="{font_size}" fill="{PALETTE["fg"]}" textLength="{prefix_width}" lengthAdjust="spacing">{escape(prefix)}</text>
  <text x="{keyword_x}" y="48" clip-path="url(#reveal)" font-family="{FONT}" font-size="{font_size}" fill="url(#keywordGradient)" textLength="{keyword_width}" lengthAdjust="spacing">{escape(keyword)}</text>
  <text x="{suffix_x}" y="48" font-family="{FONT}" font-size="{font_size}" fill="{PALETTE["fg"]}" textLength="{suffix_width}" lengthAdjust="spacing">{escape(suffix)}</text>
  <rect class="section-cursor" x="{keyword_x}" y="33" width="2.5" height="20" rx="1.25" fill="{PALETTE["accent"]}">
    <animate
      attributeName="x"
      values="{cursor_position_values(keyword_x, len(keyword), character_width)}"
      calcMode="discrete"
      dur="{typing_duration:.1f}s"
      begin="0.25s"
      fill="freeze"
    />
  </rect>

  <line x1="24" y1="64" x2="{width - 24}" y2="64" stroke="{PALETTE["border"]}" stroke-width="1.5" stroke-linecap="round" opacity="0.8"/>

{content_markup}
</svg>
"""

    (OUT / filename).write_text(svg, encoding="utf-8")


def render_skills_card():
    """Write the skills card with the skillicons row inside it."""
    data = fetch_remote_svg(SKILLICONS_URL)
    source_width, source_height = svg_size(data)
    scale = min(1.0, 640 / source_width)
    draw_width = source_width * scale
    draw_height = source_height * scale
    x = (720 - draw_width) / 2

    content = inline_svg(
        data,
        x=x,
        y=78,
        width=draw_width,
        height=draw_height,
        id_prefix="skills_",
    )
    section_card_svg("skills.svg", "skills", draw_height, content)


def render_desktop_card():
    """Write the desktop card with the niri and noctalia logos inside it."""
    niri = read_local_svg("assets/niri-icon.svg")
    noctalia = read_local_svg("assets/noctalia.svg")

    logo_width = 56
    logo_height = 48
    gap = 28
    total_width = logo_width * 2 + gap
    start_x = (720 - total_width) / 2
    noctalia_x = start_x + logo_width + gap

    content = "\n".join([
        inline_svg(
            niri,
            x=start_x,
            y=78,
            width=logo_width,
            height=logo_height,
            id_prefix="niri_",
        ),
        inline_svg(
            noctalia,
            x=noctalia_x,
            y=78,
            width=logo_width,
            height=logo_height,
            id_prefix="noctalia_",
        ),
    ])
    section_card_svg("desktop.svg", "desktop", logo_height, content)


def render_hobbies_card():
    """Write the hobbies card with the badge row inside it."""
    badges = [fetch_remote_svg(url) for url in HOBBIES_BADGES]
    sizes = [svg_size(data) for data in badges]
    gap = 8

    total_width = sum(width for width, _ in sizes) + gap * (len(sizes) - 1)
    scale = min(1.0, 680 / total_width)
    content_height = max(height for _, height in sizes) * scale
    x = (720 - total_width * scale) / 2

    parts = []
    for index, (data, (width, height)) in enumerate(zip(badges, sizes)):
        draw_width = width * scale
        draw_height = height * scale
        parts.append(
            inline_svg(
                data,
                x=x,
                y=78,
                width=draw_width,
                height=draw_height,
                id_prefix=f"badge{index}_",
            )
        )
        x += draw_width + gap * scale

    section_card_svg("hobbies.svg", "hobbies", content_height, "\n".join(parts))


def render_divider():
    """Write a thin gradient divider for separating README sections."""
    width = 560
    height = 6

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="">
  <defs>
    <linearGradient id="dividerGradient" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{PALETTE["accent"]}" stop-opacity="0"/>
      <stop offset="20%" stop-color="{PALETTE["accent"]}" stop-opacity="0.9"/>
      <stop offset="55%" stop-color="{PALETTE["purple"]}" stop-opacity="1"/>
      <stop offset="80%" stop-color="{PALETTE["pink"]}" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="{PALETTE["pink"]}" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <line x1="10" y1="3" x2="{width - 10}" y2="3" stroke="url(#dividerGradient)" stroke-width="2" stroke-linecap="round"/>
</svg>
"""

    (OUT / "divider.svg").write_text(svg, encoding="utf-8")


def render_streak(days):
    """Write the GitHub streak card."""
    stats = compute_streaks(days)
    width = 700
    height = 204
    ring_y = 76

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="GitHub streak stats">
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="{PALETTE["bg"]}" stroke="{PALETTE["border"]}" stroke-width="2"/>

  <g font-family="{FONT}" text-anchor="middle">
    <!-- Column separators -->
    <line x1="233" y1="34" x2="233" y2="170" stroke="{PALETTE["border"]}" stroke-width="1.5"/>
    <line x1="467" y1="34" x2="467" y2="170" stroke="{PALETTE["border"]}" stroke-width="1.5"/>

    <!-- Total contributions -->
    <text x="117" y="88" font-size="34" font-weight="700" fill="{PALETTE["violet"]}">{stats["total"]:,}</text>
    <text x="117" y="116" font-size="13" fill="{PALETTE["pink"]}">Total Contributions</text>
    <text x="117" y="140" font-size="11" fill="{PALETTE["cyan"]}">{escape(format_full_date(stats["first_date"]))} - Present</text>

    <!-- Current streak -->
    <circle cx="350" cy="{ring_y}" r="30" fill="none" stroke="{PALETTE["pink"]}" stroke-width="5"/>
    <path d="M350 30c4 5 6 8 6 12a6 6 0 0 1-12 0c0-2 1-4 3-6 0 2 1 3 2 3 0-3 0-6 1-9z" fill="{PALETTE["red"]}"/>
    <text x="350" y="{ring_y + 8}" font-size="24" font-weight="700" fill="{PALETTE["yellow"]}">{stats["current"]}</text>
    <text x="350" y="126" font-size="13" font-weight="700" fill="{PALETTE["yellow"]}">Current Streak</text>
    <text x="350" y="148" font-size="11" fill="{PALETTE["cyan"]}">{escape(format_short_date(stats["last_date"]))}</text>

    <!-- Longest streak -->
    <text x="583" y="88" font-size="34" font-weight="700" fill="{PALETTE["violet"]}">{stats["longest"]}</text>
    <text x="583" y="116" font-size="13" fill="{PALETTE["pink"]}">Longest Streak</text>
    <text x="583" y="140" font-size="11" fill="{PALETTE["cyan"]}">{escape(format_date_range(stats["longest_start"], stats["longest_end"]))}</text>
  </g>
</svg>
"""

    (OUT / "streak.svg").write_text(svg, encoding="utf-8")


def render_activity(days):
    """Write the 30-day contribution graph."""
    window = days[-30:]
    width = 900
    height = 330
    left = 64
    right = 28
    top = 56
    bottom = 52
    plot_width = width - left - right
    plot_height = height - top - bottom
    count = len(window)

    counts = [value for _, value in window]
    max_count = max(counts) if counts else 0
    step = max(1, math.ceil(max_count / 5)) if max_count > 0 else 1
    y_max = step * 5

    def x_position(index):
        if count <= 1:
            return left
        return left + (plot_width * index / (count - 1))

    def y_position(value):
        return top + plot_height - (value / y_max) * plot_height

    points = [
        (x_position(index), y_position(value))
        for index, (_, value) in enumerate(window)
    ]

    line_points = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)

    area_path = ""
    if points:
        area_path = (
            f"M {points[0][0]:.1f} {top + plot_height:.1f} "
            + " ".join(f"L {x:.1f} {y:.1f}" for x, y in points)
            + f" L {points[-1][0]:.1f} {top + plot_height:.1f} Z"
        )

    grid = []

    # Horizontal grid lines and Y-axis labels.
    for index in range(6):
        value = step * index
        y = y_position(value)
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" '
            f'stroke="{PALETTE["border"]}" stroke-width="1" stroke-dasharray="2 5"/>'
        )
        grid.append(
            f'<text x="{left - 10}" y="{y + 4:.1f}" font-size="10" '
            f'fill="{PALETTE["fg"]}" text-anchor="end">{value}</text>'
        )

    # Vertical grid lines and X-axis day numbers.
    label_every = 1 if count <= 31 else math.ceil(count / 15)
    for index in range(count):
        x = x_position(index)
        grid.append(
            f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + plot_height}" '
            f'stroke="{PALETTE["border"]}" stroke-width="1" stroke-opacity="0.35"/>'
        )

        if index % label_every == 0:
            grid.append(
                f'<text x="{x:.1f}" y="{height - 26}" font-size="9" '
                f'fill="{PALETTE["cyan"]}" text-anchor="middle">{index + 1}</text>'
            )

    point_markers = "\n".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="{PALETTE["yellow"]}" '
        f'stroke="{PALETTE["bg"]}" stroke-width="1.5"/>'
        for x, y in points
    )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Contribution graph, last 30 days">
  <defs>
    <linearGradient id="areaGradient" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{PALETTE["area"]}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{PALETTE["area"]}" stop-opacity="0.03"/>
    </linearGradient>
  </defs>

  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="{PALETTE["bg"]}" stroke="{PALETTE["border"]}" stroke-width="2"/>

  <g font-family="{FONT}">
    <text x="{left}" y="34" font-size="14" font-weight="700" fill="{PALETTE["pink"]}">Contribution graph</text>
    <text x="{width - right}" y="34" font-size="10" fill="{PALETTE["dim"]}" text-anchor="end">last 30 days</text>

    {"".join(grid)}

    <path d="{area_path}" fill="url(#areaGradient)"/>
    <polyline points="{line_points}" fill="none" stroke="{PALETTE["purple"]}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>

    {point_markers}

    <text x="{left + plot_width / 2:.1f}" y="{height - 8}" font-size="10" fill="{PALETTE["dim"]}" text-anchor="middle">Days</text>
    <text x="18" y="{top + plot_height / 2:.1f}" font-size="10" fill="{PALETTE["dim"]}" text-anchor="middle" transform="rotate(-90 18 {top + plot_height / 2:.1f})">Contributions</text>
  </g>
</svg>
"""

    (OUT / "activity.svg").write_text(svg, encoding="utf-8")


def render_languages(languages):
    """Write the most-used-languages card."""
    width = 620
    rows = languages[:8]
    row_height = 34
    top_padding = 66
    height = top_padding + max(1, len(rows)) * row_height + 18
    total_bytes = sum(size for _, size in languages)

    bar_colors = [
        PALETTE["accent"],
        PALETTE["cyan"],
        PALETTE["purple"],
        PALETTE["pink"],
        PALETTE["violet"],
        PALETTE["yellow"],
        PALETTE["red"],
        PALETTE["lav"],
    ]

    body = []

    if not rows:
        body.append(
            f'<text x="{width // 2}" y="{top_padding + 24}" font-size="12" '
            f'fill="{PALETTE["dim"]}" text-anchor="middle">No language data</text>'
        )

    for index, (name, size) in enumerate(rows):
        percentage = (size / total_bytes * 100) if total_bytes else 0
        row_y = top_padding + index * row_height
        color = bar_colors[index % len(bar_colors)]
        bar_width = (width - 56) * (percentage / 100)

        body.append(
            f'<text x="28" y="{row_y + 10}" font-size="12" '
            f'fill="{PALETTE["fg"]}">{escape(name)}</text>'
        )
        body.append(
            f'<text x="{width - 28}" y="{row_y + 10}" font-size="11" '
            f'fill="{PALETTE["lav"]}" text-anchor="end">{percentage:.1f}%</text>'
        )
        body.append(
            f'<rect x="28" y="{row_y + 17}" width="{width - 56}" height="7" '
            f'rx="3.5" fill="{PALETTE["border"]}"/>'
        )
        body.append(
            f'<rect x="28" y="{row_y + 17}" width="{max(bar_width, 0.01):.1f}" '
            f'height="7" rx="3.5" fill="{color}"/>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Most used languages">
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="{PALETTE["bg"]}" stroke="{PALETTE["border"]}" stroke-width="2"/>

  <g font-family="{FONT}">
    <text x="28" y="38" font-size="16" font-weight="700" fill="{PALETTE["violet"]}">Most used languages</text>
    {"".join(body)}
  </g>
</svg>
"""

    (OUT / "languages.svg").write_text(svg, encoding="utf-8")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    days = fetch_contributions()

    render_header()
    render_skills_card()
    render_desktop_card()
    render_hobbies_card()
    render_divider()
    render_streak(days)
    render_activity(days)

    languages = fetch_languages()
    render_languages(languages)

    total = sum(count for _, count in days)
    print(
        f"Rendered widgets for {LOGIN}: "
        f"{total} contributions, {len(languages)} languages"
    )


if __name__ == "__main__":
    main()
