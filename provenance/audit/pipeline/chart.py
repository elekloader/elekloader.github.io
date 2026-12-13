# SPDX-License-Identifier: GPL-3.0-or-later
"""The chart on the provenance page, drawn from results/components.tsv, credit-headers.tsv and robustness.tsv.

    python chart.py light|dark

Writes ../../modwerk-elekloader-provenance.png (light) or -dark.png, next to the provenance page.
Colours: the two categorical slots of a palette checked for colour-blind separation and contrast in both themes.
"""
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from common import read_tsv

THEME = sys.argv[1] if len(sys.argv) > 1 else "light"
if THEME == "dark":
    INK, INK2, GRID, AXIS, SURF, LINK, MUTED = "#efefef", "#9c9c9c", "#303030", "#474747", "#191919", "#474747", "#7a7a7a"
    WRITTEN, RENAMED = "#e76624", "#338ced"
else:
    INK, INK2, GRID, AXIS, SURF, LINK, MUTED = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff", "#c2c2c2", "#9c9c9c"
    WRITTEN, RENAMED = "#f47230", "#257de0"
plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]

comps = {r["id"]: r for r in read_tsv("components.tsv")}
heads = {}
for r in read_tsv("credit-headers.tsv"):
    n, k = heads.get(r["component"], (0, 0))
    heads[r["component"]] = (n + 1, k + (r["credits_origin"] == "yes"))


def row(cid):
    c = comps[cid]
    w, r = round(float(c["el_raw"]) * 100), round(float(c["el_renamed"]) * 100)
    t = int(c["tokens"])
    size = f"{t / 1e6:.1f}M" if t >= 1_000_000 else (f"{t / 1000:.1f}k" if t >= 1000 else f"{t}")
    detail = f"{int(c['files']):,} files, {size} tokens"
    if c["kind"] == "credited copy":
        credit = "credited"
    elif c["kind"] == "relabelled":
        n, k = heads.get(cid, (0, 0))
        credit = "no credit in files" if k == 0 else f"credit in {k} of {n} files"
    else:
        credit = ""
    return (c["label"], detail, w, r, credit)


by_kind = lambda kind: sorted((i for i in comps if comps[i]["kind"] == kind), key=lambda i: -float(comps[i]["el_raw"]))
langs = [r for r in read_tsv("robustness.tsv") if r["group"].startswith("rest: ") and r["variant"] == "12 tokens (published)"]
lo_hi = lambda k: (round(min(float(r[k]) for r in langs) * 100), round(max(float(r[k]) for r in langs) * 100))
sections = [
    ("COPIED, WITH CREDIT", [row(i) for i in by_kind("credited copy")]),
    ("REWRITTEN AND RELABELLED “MODWERK’S OWN”", [row(i) for i in by_kind("relabelled")]),
    ("NOT COUNTED AGAINST MODWERK", [row(i) for i in by_kind("not counted")]),
    ("FOR COMPARISON", [row("rest")]),
]

rows, y, heads_y = [], 0.0, []
for title, items in sections:
    heads_y.append((y, title)); y += 0.9
    for it in items:
        rows.append((y, *it)); y += 1.0
    y += 0.35
ymax = y - 0.35

fig = plt.figure(figsize=(12, 9.6), dpi=200, facecolor=SURF)
ax = fig.add_axes([0.335, 0.14, 0.47, 0.68])
ax.set_xlim(0, 100); ax.set_ylim(ymax, -0.6); ax.set_facecolor(SURF)
for x in range(0, 101, 25):
    ax.axvline(x, color=GRID, lw=0.8, zorder=0)
ax.set_xticks(range(0, 101, 25)); ax.set_xticklabels([f"{x}%" for x in range(0, 101, 25)], color=INK2, fontsize=10)
ax.tick_params(axis="x", length=0, pad=6); ax.set_yticks([])
for s in ax.spines.values():
    s.set_visible(False)
ax.spines["bottom"].set_visible(True); ax.spines["bottom"].set_color(AXIS)
ax.set_xlabel("Share of the component’s code found in elekloader’s history", color=INK2, fontsize=10.5, labelpad=8)

tr = ax.get_yaxis_transform()
for hy, title in heads_y:
    ax.text(-0.64, hy + 0.1, title, transform=tr, fontsize=9.5, fontweight="bold", color=INK2, va="center")
for (yy, label, detail, w, r, credit) in rows:
    muted = label.startswith("All other")
    cw, cr = (MUTED, MUTED) if muted else (WRITTEN, RENAMED)
    ax.plot([w, r], [yy, yy], color=LINK, lw=2.2, zorder=1, solid_capstyle="round")
    ax.scatter([w], [yy], s=95, color=cw, edgecolor=SURF, linewidth=2, zorder=3, marker="o", clip_on=False)
    ax.scatter([r], [yy], s=110, color=cr, edgecolor=SURF, linewidth=2, zorder=3, marker="D", clip_on=False)
    tc = INK2 if muted else INK
    if r - w >= 1:
        ax.text(w - 2.2, yy, f"{w}%", ha="right", va="center", fontsize=9.5, color=tc)
        ax.text(r + 2.2, yy, f"{r}%", ha="left", va="center", fontsize=9.5, color=tc)
    else:
        ax.text(r + 2.2, yy, f"{w}%", ha="left", va="center", fontsize=9.5, color=tc)
    ax.text(-0.64, yy - 0.13, label, transform=tr, fontsize=11, color=INK2 if muted else INK, va="center")
    ax.text(-0.64, yy + 0.25, detail, transform=tr, fontsize=8.5, color=INK2, va="center")
    if credit:
        good = credit == "credited"
        ax.text(1.12, yy, ("✓ " if good else "✗ ") + credit, transform=tr, fontsize=9.5,
                color=INK if good else INK2, va="center", fontweight="bold" if good else "normal")
ax.text(1.12, -0.45, "File headers", transform=tr, fontsize=9.5, color=INK2, va="center", fontweight="bold")

fig.text(0.04, 0.957, "Modwerk’s “own” firmware cores and builders still match elekloader’s code",
         fontsize=17, fontweight="bold", color=INK)
fig.text(0.04, 0.922, "Share of each component’s code that also appears in elekloader’s git history, as written and with "
         "every name replaced.\nA wide gap means the code was renamed but kept its structure. Modwerk main 0c11f95, "
         "13 December 2026.", fontsize=10.5, color=INK2, va="top", linespacing=1.4)
handles = [Line2D([], [], marker="o", ls="", color=WRITTEN, markersize=9, label="Names as written"),
           Line2D([], [], marker="D", ls="", color=RENAMED, markersize=8.5, label="Names removed (catches renamed copies)")]
fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.335, 0.872), ncol=2, frameon=False, fontsize=10,
           labelcolor=INK, handletextpad=0.4, columnspacing=1.6)
(w0, w1), (r0, r1) = lo_hi("el_raw"), lo_hi("el_renamed")
fig.text(0.04, 0.025,
         "Data: git history of repeat98/modwerk and elekloader/elekloader (all branches, tags and pull-request heads). A token counts as matching if it sits\n"
         "in a run of ≥12 tokens also found in elekloader; comments stripped; test files left out. Components are fixed by path before scoring. Split by language,\n"
         f"all other Modwerk code scores {w0}–{w1}% as written and {r0}–{r1}% with names removed. Scripts, inputs and robustness checks: elekloader.github.io/provenance/audit/",
         fontsize=8, color=INK2, va="bottom", linespacing=1.45)
out = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                   "modwerk-elekloader-provenance" + ("-dark" if THEME == "dark" else "") + ".png")
fig.savefig(out, facecolor=SURF)
print("wrote", out)
