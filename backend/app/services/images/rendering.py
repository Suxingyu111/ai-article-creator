# ruff: noqa: E501

from __future__ import annotations

from app.ai.schemas import VisualSlotPlan
from app.services.images.safety import escape_svg_text, sanitize_svg

_PALETTE = {
    "pexels": ("#0f766e", "#ecfeff", "#14b8a6"),
    "nano_banana": ("#b45309", "#fffbeb", "#f59e0b"),
    "mermaid": ("#1d4ed8", "#eff6ff", "#60a5fa"),
    "iconify": ("#6d28d9", "#f5f3ff", "#a78bfa"),
    "bing_meme": ("#be123c", "#fff1f2", "#fb7185"),
    "svg": ("#334155", "#f8fafc", "#64748b"),
}


def render_provider_svg(
    *,
    provider: str,
    slot: VisualSlotPlan,
    label: str,
    variant: str = "concept",
) -> bytes:
    aria_title = escape_svg_text(slot.caption, limit=80)
    title = _svg_text_block(
        slot.caption,
        x=104,
        y=220,
        fill="#0f172a",
        font_size=40,
        font_weight="700",
        max_units=42,
        max_lines=2,
        line_height=50,
        limit=96,
    )
    intent = _svg_text_block(
        slot.visual_intent,
        x=104,
        y=316,
        fill="#334155",
        font_size=25,
        max_units=66,
        max_lines=2,
        line_height=34,
        limit=132,
    )
    excerpt = _svg_text_block(
        slot.paragraph_excerpt,
        x=104,
        y=548,
        fill="#64748b",
        font_size=21,
        max_units=78,
        max_lines=2,
        line_height=30,
        limit=140,
    )
    label_text = escape_svg_text(label, limit=48)
    stroke, background, accent = _PALETTE.get(provider, _PALETTE["svg"])
    body = _variant_body(variant=variant, stroke=stroke, accent=accent)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" viewBox="0 0 1200 675" role="img" aria-label="{aria_title}">
  <rect width="1200" height="675" fill="{background}"/>
  <rect x="60" y="58" width="1080" height="559" rx="30" fill="#ffffff" stroke="{stroke}" stroke-width="4"/>
  <rect x="92" y="92" width="238" height="54" rx="27" fill="{stroke}"/>
  <text x="120" y="128" fill="#ffffff" font-family="Arial, sans-serif" font-size="26" font-weight="700">{label_text}</text>
  {body}
  {title}
  {intent}
  {excerpt}
</svg>"""
    return sanitize_svg(svg).encode("utf-8")


def _variant_body(*, variant: str, stroke: str, accent: str) -> str:
    if variant == "diagram":
        return (
            f'<rect x="146" y="372" width="180" height="78" rx="18" fill="#eef2ff" '
            f'stroke="{stroke}" stroke-width="3"/>'
            f'<rect x="510" y="372" width="180" height="78" rx="18" fill="#eef2ff" '
            f'stroke="{stroke}" stroke-width="3"/>'
            f'<rect x="874" y="372" width="180" height="78" rx="18" fill="#eef2ff" '
            f'stroke="{stroke}" stroke-width="3"/>'
            f'<path d="M326 411 H510 M690 411 H874" stroke="{accent}" stroke-width="10" '
            'stroke-linecap="round"/>'
            f'<circle cx="236" cy="411" r="22" fill="{accent}"/>'
            f'<circle cx="600" cy="411" r="22" fill="{accent}"/>'
            f'<circle cx="964" cy="411" r="22" fill="{accent}"/>'
        )
    if variant == "icon":
        return (
            f'<circle cx="260" cy="414" r="58" fill="{accent}" opacity="0.95"/>'
            f'<circle cx="600" cy="414" r="58" fill="{stroke}" opacity="0.95"/>'
            f'<circle cx="940" cy="414" r="58" fill="{accent}" opacity="0.95"/>'
            '<path d="M236 414 l18 18 l36 -42" stroke="#ffffff" stroke-width="12" '
            'fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
            '<path d="M600 374 v80 M560 414 h80" stroke="#ffffff" stroke-width="12" '
            'stroke-linecap="round"/>'
            '<path d="M906 438 l34 -68 l34 68 Z" fill="#ffffff"/>'
        )
    if variant == "meme":
        return (
            f'<rect x="176" y="382" width="848" height="92" rx="30" fill="{accent}" '
            'opacity="0.16"/>'
            f'<path d="M220 430 H980" stroke="{stroke}" stroke-width="10" '
            'stroke-linecap="round" opacity="0.18"/>'
            f'<circle cx="268" cy="430" r="22" fill="{accent}"/>'
            f'<circle cx="932" cy="430" r="22" fill="{accent}"/>'
            f'<path d="M332 430 C444 372 540 488 650 424 C764 358 848 416 914 384" '
            f'stroke="{stroke}" stroke-width="11" fill="none" stroke-linecap="round"/>'
        )
    if variant == "photo":
        return (
            f'<rect x="142" y="350" width="916" height="136" rx="22" fill="{accent}" opacity="0.18"/>'
            f'<path d="M168 482 C260 378 330 430 412 370 C514 294 604 462 710 356 '
            f'C812 256 922 352 1040 284" fill="none" stroke="{stroke}" stroke-width="14" '
            'stroke-linecap="round"/>'
            f'<circle cx="300" cy="398" r="34" fill="{accent}"/>'
            '<rect x="812" y="330" width="104" height="156" rx="12" fill="#e2e8f0"/>'
            '<rect x="838" y="362" width="16" height="28" fill="#ffffff"/>'
            '<rect x="874" y="362" width="16" height="28" fill="#ffffff"/>'
        )
    return (
        f'<path d="M164 450 C284 312 392 520 512 360 C632 204 736 412 872 278 '
        f'C938 202 1006 212 1062 260" fill="none" stroke="{stroke}" stroke-width="14" '
        'stroke-linecap="round"/>'
        f'<circle cx="244" cy="410" r="32" fill="{accent}"/>'
        f'<circle cx="512" cy="360" r="32" fill="{accent}"/>'
        f'<circle cx="872" cy="278" r="32" fill="{accent}"/>'
    )


def _svg_text_block(
    value: str,
    *,
    x: int,
    y: int,
    fill: str,
    font_size: int,
    max_units: int,
    max_lines: int,
    line_height: int,
    limit: int,
    font_weight: str | None = None,
) -> str:
    attrs = (
        f'x="{x}" y="{y}" fill="{fill}" font-family="Arial, sans-serif" '
        f'font-size="{font_size}"'
    )
    if font_weight:
        attrs = f'{attrs} font-weight="{font_weight}"'
    tspans = []
    for index, line in enumerate(_wrap_svg_lines(value, max_units=max_units, max_lines=max_lines, limit=limit)):
        dy = 0 if index == 0 else line_height
        tspans.append(f'<tspan x="{x}" dy="{dy}">{escape_svg_text(line, limit=limit)}</tspan>')
    return f'<text {attrs}>{"".join(tspans)}</text>'


def _wrap_svg_lines(
    value: str,
    *,
    max_units: int,
    max_lines: int,
    limit: int,
) -> list[str]:
    text = " ".join(value.strip().split())[:limit]
    if not text:
        return [""]
    lines: list[str] = []
    current = ""
    current_units = 0
    for char in text:
        char_units = _char_units(char)
        if current and current_units + char_units > max_units:
            lines.append(current)
            current = char
            current_units = char_units
            if len(lines) == max_lines:
                break
            continue
        current += char
        current_units += char_units
    if len(lines) < max_lines and current:
        lines.append(current)
    consumed = sum(len(line) for line in lines)
    if consumed < len(text) and lines:
        lines[-1] = _trim_with_ellipsis(lines[-1], max_units=max_units)
    return lines or [text[:max_units]]


def _char_units(char: str) -> int:
    return 1 if ord(char) < 128 else 2


def _trim_with_ellipsis(value: str, *, max_units: int) -> str:
    suffix = "..."
    while value and _line_units(f"{value}{suffix}") > max_units:
        value = value[:-1]
    return f"{value}{suffix}"


def _line_units(value: str) -> int:
    return sum(_char_units(char) for char in value)
