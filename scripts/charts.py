"""Dependency-free SVG cards for the profile README (GitHub dark style)."""

from html import escape

BG = "#0d1117"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#7d8590"
GRID = "#21262d"
ACCENT = "#3fb950"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def _card(width, height, title, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">'
        f'<title>{escape(title)}</title>'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" '
        f'fill="{BG}" stroke="{BORDER}"/>'
        f'<g font-family="{FONT}">'
        f'<text x="20" y="32" fill="{TEXT}" font-size="15" font-weight="600">{escape(title)}</text>'
        f'{body}</g></svg>'
    )


def _bar(x, y, w, h, color=ACCENT):
    """Vertical bar with a rounded top anchored to the baseline."""
    if h <= 0:
        return ""
    r = min(3, w / 2, h)
    return (f'<path d="M{x:.1f},{y + h:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} '
            f'H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{y + h:.1f} Z" '
            f'fill="{color}"/>')


def _nice_max(v):
    if v <= 4:
        return max(v, 1)
    for step in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if v <= step * 4:
            return -(-v // step) * step
    return v


def _y_axis(x0, x1, top, height, vmax):
    out = []
    for frac in (0, 0.5, 1):
        y = top + height - frac * height
        val = round(vmax * frac)
        out.append(f'<line x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{x0 - 6}" y="{y + 4:.1f}" fill="{MUTED}" font-size="10" '
                   f'text-anchor="end">{val}</text>')
    return "".join(out)


def contributions_card(weeks, total, commits, repos, private_repos, width=840):
    """weeks: list of (label 'Mon YY' or '', count) for the last 52 weeks."""
    height = 210
    stats = (f'<text x="20" y="72" fill="{TEXT}" font-size="30" font-weight="600">{total:,}</text>'
             f'<text x="20" y="92" fill="{MUTED}" font-size="12">contributions in the last year</text>'
             f'<text x="20" y="124" fill="{TEXT}" font-size="13">{commits:,} '
             f'<tspan fill="{MUTED}">commits</tspan></text>'
             f'<text x="20" y="146" fill="{TEXT}" font-size="13">{repos} '
             f'<tspan fill="{MUTED}">repositories</tspan></text>'
             f'<text x="20" y="168" fill="{TEXT}" font-size="13">{private_repos} '
             f'<tspan fill="{MUTED}">of them private</tspan></text>')
    x0, x1, top, ph = 230, width - 20, 52, 118
    vmax = _nice_max(max((c for _, c in weeks), default=0))
    n = max(len(weeks), 1)
    slot = (x1 - x0) / n
    bw = max(slot - 2, 1)  # 2px gap between bars
    parts = [_y_axis(x0, x1, top, ph, vmax)]
    for i, (label, count) in enumerate(weeks):
        h = ph * count / vmax if vmax else 0
        parts.append(_bar(x0 + i * slot + 1, top + ph - h, bw, h))
        if label:
            parts.append(f'<text x="{x0 + i * slot + slot / 2:.1f}" y="{top + ph + 16}" '
                         f'fill="{MUTED}" font-size="10" text-anchor="middle">{escape(label)}</text>')
    counts = [c for _, c in weeks]
    if counts and max(counts):
        best = max(range(len(counts)), key=counts.__getitem__)
        avg = sum(counts) / len(counts)
        parts.append(f'<text x="{x1}" y="32" fill="{MUTED}" font-size="11" text-anchor="end">'
                     f'per week · avg {avg:.1f} · best {counts[best]}</text>')
        bx = x0 + best * slot + slot / 2
        by = top + ph - ph * counts[best] / vmax - 5
        parts.append(f'<text x="{bx:.1f}" y="{by:.1f}" fill="{TEXT}" font-size="10" '
                     f'text-anchor="middle">{counts[best]}</text>')
    return _card(width, height, "Contributions", stats + "".join(parts))


def languages_card(lang_counts, width=410, top_n=6, min_height=0):
    """lang_counts: list of (language, commits), sorted desc."""
    total = sum(c for _, c in lang_counts) or 1
    rows = list(lang_counts[:top_n])
    rest = sum(c for _, c in lang_counts[top_n:])
    if rest:
        rows.append(("Other", rest))
    height = max(62 + max(len(rows), 1) * 26 + 12, min_height)
    x0, x1 = 140, width - 84
    parts = []
    if not rows:
        parts.append(f'<text x="20" y="70" fill="{MUTED}" font-size="12">No data yet</text>')
    vmax = max((c for _, c in rows), default=1)
    for i, (lang, count) in enumerate(rows):
        y = 56 + i * 26
        w = (x1 - x0) * count / vmax
        name = lang if len(lang) <= 16 else lang[:15] + "…"
        color = MUTED if lang == "Other" else ACCENT
        parts.append(f'<text x="{20}" y="{y + 13}" fill="{TEXT}" font-size="12">{escape(name)}</text>')
        if w > 0:
            r = min(3, w / 2)
            parts.append(f'<path d="M{x0},{y + 2} H{x0 + w - r:.1f} Q{x0 + w:.1f},{y + 2} '
                         f'{x0 + w:.1f},{y + 2 + r:.1f} V{y + 16 - r:.1f} Q{x0 + w:.1f},{y + 16} '
                         f'{x0 + w - r:.1f},{y + 16} H{x0} Z" fill="{color}"/>')
        parts.append(f'<text x="{x0 + w + 6:.1f}" y="{y + 13}" fill="{MUTED}" font-size="11">'
                     f'{100 * count / total:.0f}% · {count}</text>')
    parts.append(f'<text x="{width - 20}" y="32" fill="{MUTED}" font-size="11" '
                 f'text-anchor="end">share of commits</text>')
    return _card(width, height, "Languages by commit", "".join(parts))


def hours_card(hour_counts, tz_label, width=410, height=None):
    """hour_counts: list of 24 ints (local time)."""
    height = height or 230
    x0, x1, top = 46, width - 16, 56
    ph = height - top - 40
    vmax = _nice_max(max(hour_counts, default=0))
    slot = (x1 - x0) / 24
    bw = slot - 2
    parts = [_y_axis(x0, x1, top, ph, vmax)]
    for h, count in enumerate(hour_counts):
        bh = ph * count / vmax if vmax else 0
        parts.append(_bar(x0 + h * slot + 1, top + ph - bh, bw, bh))
        if h % 6 == 0 or h == 23:
            parts.append(f'<text x="{x0 + h * slot + slot / 2:.1f}" y="{top + ph + 16}" '
                         f'fill="{MUTED}" font-size="10" text-anchor="middle">{h:02d}h</text>')
    label = escape(tz_label)
    if any(hour_counts):
        peak = max(range(24), key=hour_counts.__getitem__)
        label = f"{label} · peak {peak:02d}h"
        px = x0 + peak * slot + slot / 2
        py = top + ph - ph * hour_counts[peak] / vmax - 5
        parts.append(f'<text x="{px:.1f}" y="{py:.1f}" fill="{TEXT}" font-size="10" '
                     f'text-anchor="middle">{hour_counts[peak]}</text>')
    parts.append(f'<text x="{width - 20}" y="32" fill="{MUTED}" font-size="11" '
                 f'text-anchor="end">{label}</text>')
    return _card(width, height, "Commits by hour", "".join(parts))
