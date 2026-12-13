# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 4: the figures on the page, one row per component, from components.json and results/scores.tsv.

    python components.py

A component's score is the average of its files' scores weighted by their size in tokens. Test files are left out,
and a file version found at several paths counts once. "All other Modwerk code" is every code file on main outside
the components: the comparison row, measured the same way.

Writes results/components.tsv (the figures) and results/component-files.tsv (which file is in which component, and
what step 3 found for it).
"""
import fnmatch
import json
import os

from common import HERE, is_test, read_tsv, write_tsv

spec = json.load(open(os.path.join(HERE, "components.json"), encoding="utf-8"))
scores = read_tsv("scores.tsv")
direction = {r["path"]: r for r in read_tsv("direction.tsv")}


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


def dated(kept):
    """Shared runs of the rows, how many each side committed first, and files by verdict."""
    d = [direction[r["path"]] for r in kept if r["path"] in direction]
    verdicts = [x["order"] for x in d]
    t = sum(int(r["tokens"]) for r in kept)
    first = sum(float(x["elekloader_first_as_written"]) * int(x["tokens"]) for x in d) / max(1, t)
    return (f"{first:.4f}", sum(int(x["shared_runs"]) for x in d), sum(int(x["elekloader_first_runs"]) for x in d),
            sum(int(x["modwerk_first_runs"]) for x in d), verdicts.count("elekloader first"),
            verdicts.count("Modwerk first"), verdicts.count("mixed"), verdicts.count("little shared as written"))


total_tokens = sum(int(r["tokens"]) for r in scores)
assigned, out, files_out = set(), [], []
for comp in spec["components"]:
    rows = [r for r in scores if member(r["path"], comp) and not is_test(r["path"])]
    tests = [r for r in scores if member(r["path"], comp) and is_test(r["path"])]
    assigned.update(r["path"] for r in rows + tests)
    kept, t, avg = weigh(rows)
    out.append((comp["id"], comp["label"], comp["kind"], len(kept), len(rows), t, f"{avg('el_raw'):.4f}",
                f"{avg('el_renamed'):.4f}", f"{avg('dk_raw'):.4f}", f"{t / total_tokens:.4f}", len(tests),
                *dated(kept)))
    files_out += [(comp["id"], r["path"], r["blob"], r["tokens"], r["el_raw"], r["el_renamed"],
                   direction[r["path"]]["elekloader_first_as_written"], direction[r["path"]]["shared_runs"],
                   direction[r["path"]]["elekloader_first_runs"],
                   direction[r["path"]]["modwerk_first_runs"],
                   direction[r["path"]]["order"]) for r in kept]

rest = [r for r in scores if r["path"] not in assigned]
kept, t, avg = weigh(rest)
strong = [r for r in kept if r["path"] in direction]
out.append(("rest", "All other Modwerk code", "comparison", len(kept), len(rest), t, f"{avg('el_raw'):.4f}",
            f"{avg('el_renamed'):.4f}", f"{avg('dk_raw'):.4f}", f"{t / total_tokens:.4f}", 0, "", "", "", "",
            *dated(strong)[4:]))

write_tsv("components.tsv", ["id", "label", "kind", "files", "paths", "tokens", "el_raw", "el_renamed", "dk_raw",
                             "share_of_modwerk", "tests_left_out", "el_raw_elekloader_first", "shared_runs", "elekloader_first_runs",
                             "modwerk_first_runs", "files_elekloader_first", "files_modwerk_first", "files_mixed",
                             "files_little_shared"], out)
write_tsv("component-files.tsv", ["component", "path", "blob", "tokens", "el_raw", "el_renamed",
                                  "elekloader_first_as_written", "shared_runs", "elekloader_first_runs",
                                  "modwerk_first_runs", "order"], files_out)

print(f"{'component':44}{'files':>6}{'tokens':>10}{'as written':>12}{'el. first':>10}{'names removed':>15}{'share':>8}"
      f"{'shared runs: elekloader first, Modwerk first':>46}   files: elekloader first / Modwerk first / mixed / little")
for r in out:
    runs = (f"{r[13] / max(1, r[12]):>36.0%}{r[14] / max(1, r[12]):>10.0%}" if r[12] != "" else f"{'':>46}")
    first = f"{float(r[11]):>10.0%}" if r[11] != "" else f"{'':>10}"
    print(f"{r[1]:44}{r[3]:>6}{r[5]:>10,}{float(r[6]):>12.0%}{first}{float(r[7]):>15.0%}{float(r[9]):>8.1%}{runs}"
          f"   {r[15]} / {r[16]} / {r[17]} / {r[18]}")
for kind in ("relabelled", "credited copy", "not counted"):
    t = sum(r[5] for r in out if r[2] == kind)
    print(f"{kind}: {sum(r[3] for r in out if r[2] == kind)} files at {sum(r[4] for r in out if r[2] == kind)} paths, "
          f"{t:,} tokens, {t / total_tokens:.2%} of Modwerk's {total_tokens:,} code tokens")
side = [r for r in strong if direction[r["path"]]["order"] == "elekloader first"]
print(f"outside the components: {len(side)} more strongly matching files whose shared code elekloader committed first, "
      f"{sum(int(r['tokens']) for r in side):,} tokens ({sum(int(r['tokens']) for r in side) / total_tokens:.2%})")
