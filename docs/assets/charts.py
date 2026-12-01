"""Draw the README charts as static SVG (light and dark). Run: python docs/assets/charts.py

Accuracy = questions answered correctly (or correctly declined) out of the 48 example questions.
"""
from pathlib import Path

OUT = Path(__file__).parent

THEMES = {
    "light": {"text": "#0b0b0b", "muted": "#52514e", "grid": "#e4e3df", "with": "#2a78d6", "without": "#eb6834"},
    "dark": {"text": "#f0efec", "muted": "#c3c2b7", "grid": "#383835", "with": "#3987e5", "without": "#d95926"},
}
FONT = "font-family=\"-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif\""

# (model, note, without tallies, with tallies)
LIFT = [
    ("Qwen3.5-9B", "small open model", 11, 44),
    ("Claude Opus 5.5", "frontier model", 31, 48),
]
# (model, note, right out of 48), all with tallies, fast mode
ALL = [
    ("Claude Opus 5.5", "", 48),
    ("Claude Sonnet 4.6", "", 48),
    ("GLM-5.3", "", 48),
    ("DeepSeek V4.1 Flash", "", 47),
    ("GPT-5.5", "", 46),
    ("Qwen3.5-9B", "open, 9B", 44),
    ("Claude Haiku 4.5", "", 44),
    ("Qwen3.5-4B", "open, 4B", 39),
]
N = 48


def bar(x0: float, y: float, w: float, h: float, color: str) -> str:
    """A bar anchored at x0 with a 4px rounded data end."""
    r = min(4, w / 2, h / 2)
    return (f'<path d="M{x0},{y} H{x0 + w - r} Q{x0 + w},{y} {x0 + w},{y + r} V{y + h - r} '
            f'Q{x0 + w},{y + h} {x0 + w - r},{y + h} H{x0} Z" fill="{color}"/>')


def axis(t: dict, x0: float, plot_w: float, top: float, bottom: float) -> list[str]:
    out = []
    for p in (0, 25, 50, 75, 100):
        x = x0 + plot_w * p / 100
        out.append(f'<line x1="{x}" y1="{top}" x2="{x}" y2="{bottom}" stroke="{t["grid"]}" stroke-width="1"/>')
        out.append(f'<text x="{x}" y="{bottom + 16}" fill="{t["muted"]}" font-size="12" text-anchor="middle">{p}%</text>')
    return out


def lift_chart(t: dict) -> str:
    W, x0, plot_w, top = 760, 190, 470, 78
    bh, gap, row = 20, 2, 76
    bottom = top + row * len(LIFT) - 14
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{bottom + 34}" viewBox="0 0 {W} {bottom + 34}" {FONT}>',
         f'<text x="0" y="22" fill="{t["text"]}" font-size="17" font-weight="600">Accuracy on 48 questions over messy spreadsheets</text>',
         # legend
         f'<rect x="0" y="40" width="12" height="12" rx="2" fill="{t["without"]}"/>',
         f'<text x="18" y="50" fill="{t["muted"]}" font-size="13">Model writes SQL on the raw file</text>',
         f'<rect x="232" y="40" width="12" height="12" rx="2" fill="{t["with"]}"/>',
         f'<text x="250" y="50" fill="{t["muted"]}" font-size="13">Same model with tallies</text>']
    s += axis(t, x0, plot_w, top - 6, bottom)
    for i, (name, note, wo, w) in enumerate(LIFT):
        y = top + i * row
        s.append(f'<text x="0" y="{y + 17}" fill="{t["text"]}" font-size="14" font-weight="600">{name}</text>')
        s.append(f'<text x="0" y="{y + 35}" fill="{t["muted"]}" font-size="12">{note}</text>')
        for j, (v, key) in enumerate(((wo, "without"), (w, "with"))):
            yy = y + j * (bh + gap)
            pct = 100 * v / N
            s.append(bar(x0, yy, plot_w * pct / 100, bh, t[key]))
            weight = "600" if key == "with" else "400"
            s.append(f'<text x="{x0 + plot_w * pct / 100 + 8}" y="{yy + 15}" fill="{t["text"]}" font-size="13" '
                     f'font-weight="{weight}">{pct:.0f}%</text>')
    s.append("</svg>")
    return "\n".join(s)


def all_chart(t: dict) -> str:
    W, x0, plot_w, top, bh, row = 760, 190, 470, 44, 18, 28
    bottom = top + row * len(ALL) - 6
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{bottom + 34}" viewBox="0 0 {W} {bottom + 34}" {FONT}>',
         f'<text x="0" y="22" fill="{t["text"]}" font-size="17" font-weight="600">Every model with tallies</text>']
    s += axis(t, x0, plot_w, top - 6, bottom)
    for i, (name, note, v) in enumerate(ALL):
        y = top + i * row
        label = name + (f' <tspan fill="{t["muted"]}" font-size="11">({note})</tspan>' if note else "")
        s.append(f'<text x="0" y="{y + 13}" fill="{t["text"]}" font-size="13">{label}</text>')
        pct = 100 * v / N
        s.append(bar(x0, y, plot_w * pct / 100, bh, t["with"]))
        s.append(f'<text x="{x0 + plot_w * pct / 100 + 8}" y="{y + 13}" fill="{t["text"]}" font-size="13">{pct:.0f}%</text>')
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    for mode, t in THEMES.items():
        (OUT / f"accuracy-lift-{mode}.svg").write_text(lift_chart(t), encoding="utf-8")
        (OUT / f"accuracy-all-{mode}.svg").write_text(all_chart(t), encoding="utf-8")
    print("wrote", sorted(p.name for p in OUT.glob("*.svg")))
