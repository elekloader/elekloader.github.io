# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 3: which way did the code go?

    python direction.py WORK

A shared run of tokens says two projects share code, not who had it first. For every strongly matching Modwerk file
(at least 150 tokens, and 25% or more as written or 60% or more with names removed), this finds the single elekloader
file version that covers most of its runs as written, then compares when that file's path first appeared in elekloader
(any pinned ref) with when the Modwerk file's path first appeared on Modwerk's main history.

"elekloader first" files are code that went from elekloader to Modwerk. "Modwerk first" files went the other way and
are excluded from every figure on the page.

Writes results/direction.tsv.
"""
import subprocess
import sys

import numpy as np

from common import (MODWERK_MAIN, audit_refs, cat_blobs, ext_of, is_code, objects, read_tsv, readable, run_hashes,
                    token_ids, tokens, tree, write_tsv)

WORK = sys.argv[1]
MW, EL = f"{WORK}/modwerk", f"{WORK}/elekloader"
MIN_TOKENS, MIN_RAW, MIN_RENAMED = 150, 0.25, 0.60

scores = read_tsv("scores.tsv")
cands = [r for r in scores if int(r["tokens"]) >= MIN_TOKENS
         and (float(r["el_raw"]) >= MIN_RAW or float(r["el_renamed"]) >= MIN_RENAMED)]
print(f"{len(cands)} strongly matching files")

runs = {}
for r, (_, data) in zip(cands, cat_blobs(MW, [r["blob"] for r in cands])):
    runs[r["path"]] = run_hashes(token_ids(tokens(readable(data) or "", ext_of(r["path"]))[0]))
wanted = np.unique(np.concatenate([h for h in runs.values() if len(h)]))

el_refs = audit_refs(EL)
el_files = {sha: path for sha, path in objects(EL, el_refs).items() if is_code(path)}
blob_runs = {}
for sha, data in cat_blobs(EL, list(el_files)):
    text = readable(data)
    if text is None:
        continue
    h = np.unique(run_hashes(token_ids(tokens(text, ext_of(el_files[sha]))[0])))
    at = np.searchsorted(wanted, h)
    at[at >= len(wanted)] = 0
    h = h[wanted[at] == h]
    if len(h):
        blob_runs[sha] = h


def first_date(repo, revs, path):
    out = subprocess.run(["git", "-C", repo, "log", "--stdin", "--format=%cd|%an", "--date=format:%Y-%m-%d %H:%M",
                          "--", path], input="\n".join(revs) + "\n", capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stdout.splitlines()
    return min(out) if out else "?|?"


rows = []
for r in cands:
    mine = runs[r["path"]]
    best, best_sha = 0.0, None
    for sha, h in blob_runs.items():
        c = float(np.isin(mine, h).mean()) if len(mine) else 0.0
        if c > best:
            best, best_sha = c, sha
    if best_sha is None:
        continue
    el_path = el_files[best_sha]
    e_date, e_author = first_date(EL, el_refs, el_path).split("|", 1)
    m_date, m_author = first_date(MW, [MODWERK_MAIN], r["path"]).split("|", 1)
    order = "elekloader first" if e_date < m_date else ("Modwerk first" if m_date < e_date else "same time")
    rows.append((r["path"], r["tokens"], r["el_raw"], r["el_renamed"], f"{best:.3f}", el_path, best_sha, e_date,
                 e_author, m_date, m_author, order))
write_tsv("direction.tsv", ["path", "tokens", "el_raw", "el_renamed", "best_single_source", "elekloader_path",
                            "elekloader_blob", "elekloader_first", "elekloader_author", "modwerk_first",
                            "modwerk_author", "order"], rows)
for o in ("elekloader first", "Modwerk first", "same time"):
    print(f"  {o}: {sum(1 for r in rows if r[-1] == o)}")
