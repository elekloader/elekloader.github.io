# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 4: the figures on the page, one row per component, from components.json and results/scores.tsv.

    python components.py

A component's score is the average of its files' scores weighted by their size in tokens. Test files are left out,
and a file version found at several paths counts once. "All other Modwerk code" is every code file on main outside
the components: the comparison row, measured the same way.

Writes results/components.tsv (the figures) and results/component-files.tsv (which file is in which component).
"""
import fnmatch
import json
import os

from common import HERE, is_test, read_tsv, write_tsv

spec = json.load(open(os.path.join(HERE, "components.json"), encoding="utf-8"))
scores = read_tsv("scores.tsv")
direction = {r["path"]: r["order"] for r in read_tsv("direction.tsv")} if os.path.exists(
    os.path.join(os.path.dirname(HERE), "results", "direction.tsv")) else {}


def member(path, comp):
    return any(fnmatch.fnmatchcase(path, p) for p in comp["paths"])


def weigh(rows):
    seen, kept = set(), []
    for r in rows:
        if r["blob"] not in seen:
            seen.add(r["blob"])
            kept.append(r)
    t = sum(int(r["tokens"]) for r in kept)
    avg = (lambda k: sum(float(r[k]) * int(r["tokens"]) for r in kept) / t) if t else (lambda k: 0.0)
    return kept, t, avg


total_tokens = sum(int(r["tokens"]) for r in scores)
assigned, out, files_out = set(), [], []
for comp in spec["components"]:
    rows = [r for r in scores if member(r["path"], comp) and not is_test(r["path"])]
    tests = [r for r in scores if member(r["path"], comp) and is_test(r["path"])]
    assigned.update(r["path"] for r in rows + tests)
    kept, t, avg = weigh(rows)
    other_way = sum(1 for r in kept if direction.get(r["path"]) == "Modwerk first")
    out.append((comp["id"], comp["label"], comp["kind"], len(kept), t, f"{avg('el_raw'):.4f}",
                f"{avg('el_renamed'):.4f}", f"{avg('dk_raw'):.4f}", f"{t / total_tokens:.4f}", len(tests), other_way))
    files_out += [(comp["id"], r["path"], r["tokens"], r["el_raw"], r["el_renamed"]) for r in kept]

rest = [r for r in scores if r["path"] not in assigned]
kept, t, avg = weigh(rest)
out.append(("rest", "All other Modwerk code", "comparison", len(kept), t, f"{avg('el_raw'):.4f}",
            f"{avg('el_renamed'):.4f}", f"{avg('dk_raw'):.4f}", f"{t / total_tokens:.4f}", 0, 0))

write_tsv("components.tsv", ["id", "label", "kind", "files", "tokens", "el_raw", "el_renamed", "dk_raw",
                             "share_of_modwerk", "tests_left_out", "files_modwerk_had_first"], out)
write_tsv("component-files.tsv", ["component", "path", "tokens", "el_raw", "el_renamed"], files_out)

print(f"{'component':44}{'files':>6}{'tokens':>10}{'as written':>12}{'names removed':>15}{'share':>8}")
for r in out:
    print(f"{r[1]:44}{r[3]:>6}{r[4]:>10,}{float(r[5]):>12.0%}{float(r[6]):>15.0%}{float(r[8]):>8.1%}")
for kind in ("relabelled", "credited copy", "mostly Modwerk's own"):
    t = sum(r[4] for r in out if r[2] == kind)
    print(f"{kind}: {t:,} tokens, {t / total_tokens:.1%} of Modwerk's {total_tokens:,} code tokens")
