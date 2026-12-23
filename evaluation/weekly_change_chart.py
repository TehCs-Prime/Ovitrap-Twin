"""Chart of the weekly change in adults, 2016-2022, with a boundary between small and big changes.

python evaluation/weekly_change_chart.py

The boundary comes from "natural breaks" (Jenks) with two groups: ignore the sign, then find the
split where the sizes inside each group are most alike. Nobody chooses a percentage.
"""
import csv

import numpy as np
from penang_history import HERE, NORMAL_UNTIL, WEEKLY

OUTPUT = HERE / "results" / "weekly_change.html"


def natural_break(sizes):
    """Middle of the gap that splits the sizes into the two most even groups."""
    x = np.sort(sizes)
    spread = [x[:i].var() * i + x[i:].var() * (len(x) - i) for i in range(1, len(x))]
    i = int(np.argmin(spread)) + 1
    return (x[i - 1] + x[i]) / 2


def load_changes():
    with WEEKLY.open(newline="") as file:
        rows = list(csv.DictReader(file))
    early = [float(r["adult_change_pct"]) for r in rows if r["week_ending"] < NORMAL_UNTIL]
    return np.array(early)


STYLE = """
.viz-root{color-scheme:light;--surface:#fff;--ink:#191919;--soft:#666;--grid:#e4e4e4;--bar:#257de0}
@media (prefers-color-scheme:dark){.viz-root{color-scheme:dark;--surface:#191919;--ink:#efefef;
--soft:#9c9c9c;--grid:#383838;--bar:#338ced}}
body{margin:0;background:var(--surface);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:820px;margin:auto;padding:24px 16px}h1{font-size:20px;margin:0}
p{color:var(--soft);margin:4px 0 12px}svg{width:100%;height:auto}text{fill:var(--soft);font-size:13px}
.bar{fill:var(--bar)}.hit{fill:transparent}.hit:hover{fill:var(--ink);fill-opacity:.08}
.grid{stroke:var(--grid)}.edge{stroke:var(--ink);stroke-dasharray:5 4}.strong{fill:var(--ink)}
#tip{min-height:24px;color:var(--ink)}td,th{padding:2px 16px 2px 0;text-align:right}
"""

if __name__ == "__main__":
    changes = load_changes()
    limit = natural_break(np.abs(changes))
    inside = int((np.abs(changes) <= limit).sum())
    up, down = int((changes > limit).sum()), int((changes < -limit).sum())

    edges = np.arange(np.floor(changes.min()), np.ceil(changes.max()) + 1)
    counts, _ = np.histogram(changes, edges)
    left, right, top, bottom = 48, 784, 48, 340
    highest = 10 * int(np.ceil(counts.max() / 10))

    def x(value):
        return left + (value - edges[0]) / (edges[-1] - edges[0]) * (right - left)

    def y(value):
        return bottom - value / highest * (bottom - top)

    parts = []
    for tick in range(0, highest + 1, 20):
        parts.append(f'<line class="grid" x1="{left}" x2="{right}" y1="{y(tick)}" y2="{y(tick)}"/>'
                     f'<text x="{left - 8}" y="{y(tick) + 4}" text-anchor="end">{tick}</text>')
    table = []
    for low, count in zip(edges, counts):
        label = f"{low:+.0f}% to {low + 1:+.0f}%: {count} weeks"
        x0, x1, h = x(low) + 1, x(low + 1) - 1, bottom - y(count)
        r = min(4, h)
        parts.append(f'<path class="bar" d="M{x0} {bottom}V{y(count) + r}q0 {-r} {r} {-r}H{x1 - r}'
                     f'q{r} 0 {r} {r}V{bottom}Z"/>'
                     f'<rect class="hit" x="{x0 - 1}" y="{top}" width="{x1 - x0 + 2}" '
                     f'height="{bottom - top}" data-tip="{label}"><title>{label}</title></rect>')
        table.append(f"<tr><td>{low:+.0f}% to {low + 1:+.0f}%</td><td>{count}</td></tr>")
    for tick in range(int(edges[0]), int(edges[-1]) + 1, 2):
        parts.append(f'<text x="{x(tick)}" y="{bottom + 20}" text-anchor="middle">{tick:+d}%</text>')
    for side in (-limit, limit):
        parts.append(f'<line class="edge" x1="{x(side)}" x2="{x(side)}" y1="{top - 8}" y2="{bottom}"/>')
    for middle, text in (((edges[0] - limit) / 2, f"Big fall: {down} weeks"),
                         (0, f"Normal: {inside} weeks"),
                         ((edges[-1] + limit) / 2, f"Big rise: {up} weeks")):
        parts.append(f'<text class="strong" x="{x(middle)}" y="{top - 20}" '
                     f'text-anchor="middle">{text}</text>')
    parts.append(f'<text x="{(left + right) / 2}" y="{bottom + 44}" text-anchor="middle">'
                 "Change in adults compared with the week before</text>")

    OUTPUT.write_text(f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Weekly change in adults</title>
<style>{STYLE}</style><body class="viz-root"><main>
<h1>Most weeks change by less than {limit:.1f}%</h1>
<p>Number of weeks by change in adult <em>Aedes</em>, {len(changes)} weeks, 2016-2022. Calculated by
the twin from estimated Penang weather, not counted mosquitoes.</p>
<svg viewBox="0 0 800 392" role="img" aria-label="Histogram of weekly change in adults">{"".join(parts)}</svg>
<div id="tip" aria-live="polite">Point at a bar to see its number of weeks.</div>
<details><summary>Show as a table</summary><table><tr><th>Change</th><th>Weeks</th></tr>{"".join(table)}</table></details>
</main><script>document.querySelectorAll(".hit").forEach(b=>b.addEventListener("pointerenter",
()=>document.getElementById("tip").textContent=b.dataset.tip))</script></body></html>
""", encoding="utf-8")
    print(f"Boundary: {limit:.1f}%. Normal {inside}, big rise {up}, big fall {down} weeks "
          f"({inside / len(changes):.0%} normal). Chart: {OUTPUT}")
