# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 7: do the figures depend on our choices?

    python robustness.py WORK

Scores every component again under each choice an auditor might question, against elekloader only:

  run length      runs of 8, 16 and 24 tokens instead of 12
  second hash     runs of 12 hashed with different coefficients: any score that moves was a hash collision
  before          only elekloader file versions first committed before the Modwerk commit that imported or relabelled
                  the component (components.json): code that elekloader could not have taken from the rewrite
  no SDK headers  the component without its include/ headers, which declare the interface
  whole commit    every non-test code file on main that the component's commit(s) touched, not only its folder
  by language     the comparison row split into assembly, C, Python, TypeScript and JavaScript

Writes results/robustness.tsv: group, variant, files, tokens, el_raw, el_renamed.
"""
import fnmatch
import json
import os
import sys

import numpy as np

from common import (COEF, HERE, MODWERK_MAIN, audit_refs, cat_blobs, covered_share, ext_of, first_seen, git, hits,
                    is_code, is_test, objects, other_coef, read_tsv, readable, run_hashes, token_ids, tokens,
                    write_tsv)

WORK = sys.argv[1]
MW, EL = f"{WORK}/modwerk", f"{WORK}/elekloader"
NEVER = 2 ** 62
LANG = {"s": "assembly", "S": "assembly", "inc": "assembly", "c": "C", "h": "C", "py": "Python", "ts": "TypeScript",
        "tsx": "TypeScript", "js": "JavaScript", "mjs": "JavaScript", "rs": "Rust"}

spec = json.load(open(os.path.join(HERE, "components.json"), encoding="utf-8"))
scores = read_tsv("scores.tsv")

# every elekloader code file version: when it was first committed, and its tokens
el_refs = audit_refs(EL)
el_files = {sha: path for sha, path in objects(EL, el_refs).items() if is_code(path)}
el_first = first_seen(EL, el_refs)[0]
corpus = []
for sha, data in cat_blobs(EL, list(el_files)):
    text = readable(data)
    if text is not None:
        a, b = tokens(text, ext_of(el_files[sha]))
        corpus.append((el_first[sha][0] if sha in el_first else NEVER, token_ids(a), token_ids(b)))
mine = {}
for r, (_, data) in zip(scores, cat_blobs(MW, [r["blob"] for r in scores])):
    a, b = tokens(readable(data), ext_of(r["path"]))
    mine[r["path"]] = (token_ids(a), token_ids(b))
print(f"{len(corpus)} elekloader code file versions, {len(mine)} Modwerk code files")


def index(coef, which):
    """Sorted distinct run hashes of the corpus, and for each the earliest commit time of a version holding it."""
    h = [np.unique(run_hashes(c[1 + which], coef)) for c in corpus]
    t = np.concatenate([np.full(len(x), c[0], np.int64) for x, c in zip(h, corpus)])
    h = np.concatenate(h)
    by = np.lexsort((t, h))
    h, t = h[by], t[by]
    first = np.ones(len(h), bool)
    first[1:] = h[1:] != h[:-1]
    return h[first], t[first]


def score_all(coef, paths, before=None):
    """{path: (as written, names removed)}; with `before`, only runs elekloader held before that commit time."""
    k, out = len(coef), {p: [0.0, 0.0] for p in paths}
    for which in (0, 1):
        h, t = index(coef, which)
        for p in paths:
            runs = run_hashes(mine[p][which], coef)
            if len(runs):
                hit, at = hits(runs, h)
                if before is not None:
                    hit &= t[at] < before
                out[p][which] = covered_share(hit, k)
    return out


def members(comp):
    return [r for r in scores if any(fnmatch.fnmatchcase(r["path"], g) for g in comp["paths"])
            and not is_test(r["path"])]


def commit_time(comp):
    return min(int(git(MW, "show", "-s", "--format=%ct", c).strip()) for c in comp.get("commits", [comp["commit"]]))


def touched(comp):
    names = set()
    for c in comp.get("commits", [comp["commit"]]):
        names |= set(git(MW, "show", "--name-only", "--format=", "--no-renames", "-m", "--first-parent", c).split("\n"))
    return [r for r in scores if (r["path"] in names or r in members(comp)) and not is_test(r["path"])]


rows = []


def add(group, variant, files, values):
    seen, kept = set(), []
    for r in files:
        if r["blob"] not in seen:
            seen.add(r["blob"])
            kept.append(r)
    t = sum(int(r["tokens"]) for r in kept)
    raw = sum(values[r["path"]][0] * int(r["tokens"]) for r in kept) / max(1, t)
    ren = sum(values[r["path"]][1] * int(r["tokens"]) for r in kept) / max(1, t)
    rows.append((group, variant, len(kept), t, f"{raw:.4f}", f"{ren:.4f}"))


published = {r["path"]: (float(r["el_raw"]), float(r["el_renamed"])) for r in scores}
in_components = {r["path"] for c in spec["components"] for r in scores
                 if any(fnmatch.fnmatchcase(r["path"], g) for g in c["paths"])}
rest = [r for r in scores if r["path"] not in in_components]
groups = [(c["id"], members(c)) for c in spec["components"]] + [("rest", rest)]
groups += [(f"rest: {lang}", [r for r in rest if LANG[ext_of(r["path"])] == lang])
           for lang in ("assembly", "C", "Python", "TypeScript", "JavaScript")]

variants = [("12 tokens (published)", published)]
second = score_all(other_coef(12), list(mine))
as_published = {r["path"]: (r["el_raw"], r["el_renamed"]) for r in scores}
moved = [p for p in mine if (f"{second[p][0]:.4f}", f"{second[p][1]:.4f}") != as_published[p]]
print(f"second hash: {len(moved)} of {len(mine)} files score differently {moved[:5]}")
variants.append(("12 tokens, second hash", second))
for k in (8, 16, 24):
    variants.append((f"{k} tokens", score_all(other_coef(k), list(mine))))
    print(f"scored with runs of {k}")
for group, files in groups:
    for name, values in variants:
        add(group, name, files, values)

for comp in spec["components"]:
    files = members(comp)
    add(comp["id"], "before the Modwerk commit", files,
        score_all(COEF, [r["path"] for r in files], before=commit_time(comp)))
    add(comp["id"], "without SDK headers", [r for r in files if "/include/" not in r["path"]], published)
    add(comp["id"], "every file the commit touched", touched(comp), published)

write_tsv("robustness.tsv", ["group", "variant", "files", "tokens", "el_raw", "el_renamed"], rows)
for r in rows:
    if r[1] in ("12 tokens (published)", "before the Modwerk commit", "without SDK headers",
                "every file the commit touched") or r[0].startswith("rest"):
        print(f"  {r[0]:18}{r[1]:32}{r[2]:>6}{r[3]:>10,}{float(r[4]):>7.0%}{float(r[5]):>7.0%}")
