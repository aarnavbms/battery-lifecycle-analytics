"""Figure for the report: the simulated ecosystem network, its strength distribution and resilience.

    python scripts/make_ecosystem_figure.py      -> docs/figures/fig06_ecosystem.png
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from batterylife.config import FIG_DIR  # noqa: E402
from batterylife.service import ecosystem  # noqa: E402

COLOURS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#7b4fc9", "#c23d7e", "#7d8b92", "#104281"]


def main() -> Path:
    E = ecosystem.load()
    pos = {n["id"]: (n["x"], n["y"]) for n in E["nodes"]}
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.9), gridspec_kw={"width_ratios": [1.25, 1, 1]})

    a = ax[0]
    maxw = max(e["weight"] for e in E["edges"])
    for e in E["edges"]:
        (x0, y0), (x1, y1) = pos[e["source"]], pos[e["target"]]
        a.plot([x0, x1], [y0, y1], color="#4a5b65", lw=0.3 + 2.2 * e["weight"] / maxw, alpha=0.12 + 0.4 * e["weight"] / maxw, zorder=1)
    maxs = max(n["strength"] for n in E["nodes"])
    a.scatter([n["x"] for n in E["nodes"]], [n["y"] for n in E["nodes"]],
              s=[20 + 600 * (n["strength"] / maxs) for n in E["nodes"]],
              c=[COLOURS[n["community"] % len(COLOURS)] for n in E["nodes"]], edgecolors="white", linewidths=0.8, zorder=2)
    for n in sorted(E["nodes"], key=lambda n: -n["betweenness"])[:3]:
        a.annotate(n["id"], (n["x"], n["y"]), xytext=(6, 6), textcoords="offset points", fontsize=8.5, weight="bold")
    for c in E["communities"]:
        lab = c["main_region"] if c["region_share"] >= 0.6 else "cross-region"
        a.scatter([], [], s=40, c=COLOURS[c["id"] % len(COLOURS)], label=f"{c['id'] + 1}: {lab} ({c['size']})")
    a.legend(fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, 0.0), frameon=False, ncol=3)
    s = E["stats"]
    a.set_title(f"Hand-off network: {s['actors']} actors, {s['communities']} communities (Q = {s['modularity_louvain']})", fontsize=10.5)
    a.axis("off"); a.set_aspect("equal")

    b = ax[1]
    for k, lab, col in (("total", "all hand-offs", "#2a78d6"), ("in", "received", "#1baf7a"), ("out", "passed on", "#eb6834")):
        pts = E["distribution"][k]
        b.step([p["k"] for p in pts], [p["p"] for p in pts], where="post", color=col, lw=1.8, label=lab)
    b.set_xscale("log"); b.set_yscale("log")
    b.set_xlabel("hand-offs handled (strength)"); b.set_ylabel("share of actors with at least this many")
    b.set_title(f"Strength distribution (Gini {s['strength_gini']}, top 10% hold {s['top10_share']:.0%})", fontsize=10.5)
    b.legend(fontsize=8.5, frameon=False); b.grid(alpha=0.25, which="both")

    c = ax[2]
    R = E["resilience"]
    style = {"Random failure": ("#7d8b92", ":"), "Highest strength first": ("#eb6834", "-"), "Highest betweenness first": ("#d03b3b", "-")}
    for name, curve in R["curves"].items():
        col, ls = style.get(name, ("#2a78d6", "-"))
        c.plot(R["fraction"], curve["reach"], ls, color=col, lw=2, marker="o", ms=3, label=name.lower())
    c.set_xlabel("share of actors removed"); c.set_ylabel("batteries that can reach a formal recycler")
    c.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0)); c.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    c.set_ylim(-0.03, 1.05); c.grid(alpha=0.25); c.legend(fontsize=8.5, frameon=False, loc="lower left")
    c.set_title("Resilience: random failure vs targeted attack", fontsize=10.5)

    fig.suptitle(f"Simulated ecosystem: {s['batteries']:,} batteries, {s['handoffs']:,} signed hand-offs", fontsize=12, y=1.0)
    fig.tight_layout()
    out = FIG_DIR / "fig06_ecosystem.png"
    fig.savefig(out, dpi=170, bbox_inches="tight")
    print("wrote", out)
    return out


if __name__ == "__main__":
    main()
