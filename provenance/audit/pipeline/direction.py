# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 3: which way did the code go?

    python direction.py WORK

A shared run of tokens says two projects share code, not who had it first. This step dates every shared run on both
sides, the same way: the earliest commit, on any pinned ref, of any code file version that holds the run, in
elekloader and in Modwerk. Commit times are compared as instants.

For each file it then gives:
  shared_as_written      the share of the file's tokens inside a run that elekloader also has (the score)
  elekloader_first_as_written  the same share, counting only runs that elekloader committed before Modwerk did
  shared_runs            how many of the file's runs elekloader also has
  elekloader_first_runs  how many of those elekloader committed before Modwerk did
  modwerk_first_runs     how many of those Modwerk committed before elekloader did
and a verdict: "elekloader first" or "Modwerk first" when that side committed at least three quarters of the shared
runs first, "mixed" otherwise, and "little shared as written" when under 10% of the file is shared as written (there
is then too little to date; such files matched only with names removed).

A run dated to one side was not necessarily taken from it by the other: several authors write for both projects, and
short idioms are written independently. The verdict says where the shared code was committed first, nothing more.

Rows: every strongly matching file (at least 150 tokens, and 25% or more as written or 60% or more with names
removed) and every file of a component, strong match or not. Each row also names the single elekloader file version
that covers most of the file, for reading the two side by side.

Writes results/direction.tsv.
"""
import fnmatch
import json
import os
import sys

import numpy as np

from common import (HERE, audit_refs, cat_blobs, covered_share, ext_of, first_seen, is_code, is_test, objects,
                    read_tsv, readable, run_hashes, token_ids, tokens, write_tsv)

WORK = sys.argv[1]
MW, EL = f"{WORK}/modwerk", f"{WORK}/elekloader"
MIN_TOKENS, MIN_RAW, MIN_RENAMED, MIN_SHARED, MAJORITY = 150, 0.25, 0.60, 0.10, 0.75
NEVER = 2 ** 62

spec = json.load(open(os.path.join(HERE, "components.json"), encoding="utf-8"))
globs = [g for c in spec["components"] for g in c["paths"]]
scores = read_tsv("scores.tsv")
strong = {r["path"] for r in scores if int(r["tokens"]) >= MIN_TOKENS
          and (float(r["el_raw"]) >= MIN_RAW or float(r["el_renamed"]) >= MIN_RENAMED)}
rows_in = [r for r in scores if r["path"] in strong
           or (any(fnmatch.fnmatchcase(r["path"], g) for g in globs) and not is_test(r["path"]))]
print(f"{len(strong)} strongly matching files; {len(rows_in)} files dated")

runs = {}
for r, (_, data) in zip(rows_in, cat_blobs(MW, [r["blob"] for r in rows_in])):
    runs[r["path"]] = run_hashes(token_ids(tokens(readable(data) or "", ext_of(r["path"]))[0]))
wanted = np.unique(np.concatenate([h for h in runs.values() if len(h)]))


def earliest(repo, keep=None):
    """For each wanted run, the earliest commit time of a code file version in this repository that holds it.
    With keep, also returns {file version: its wanted runs}."""
    refs = audit_refs(repo)
    files = {sha: path for sha, path in objects(repo, refs).items() if is_code(path)}
    first = first_seen(repo, refs)[0]
    when, kept = np.full(len(wanted), NEVER, np.int64), {}
    for sha, data in cat_blobs(repo, list(files)):
        text = readable(data)
        if text is None or sha not in first:
            continue
        h = np.unique(run_hashes(token_ids(tokens(text, ext_of(files[sha]))[0])))
        at = np.searchsorted(wanted, h)
        at[at >= len(wanted)] = 0
        at = at[wanted[at] == h]
        if len(at):
            np.minimum.at(when, at, first[sha][0])
            if keep is not None:
                kept[sha] = at
    return when, kept, first, files


el_when, el_runs, el_first, el_files = earliest(EL, keep=True)
mw_when = earliest(MW)[0]

rows = []
for r in rows_in:
    mine = runs[r["path"]]
    at = np.searchsorted(wanted, mine)
    theirs, ours = el_when[at], mw_when[at]
    shared = theirs < NEVER
    any_, n, el_, mw_ = (covered_share(shared), int(shared.sum()), int((shared & (theirs < ours)).sum()),
                         int((shared & (ours < theirs)).sum()))
    el_cov = covered_share(shared & (theirs < ours))
    if any_ < MIN_SHARED:
        verdict = "little shared as written"
    elif el_ >= MAJORITY * n:
        verdict = "elekloader first"
    elif mw_ >= MAJORITY * n:
        verdict = "Modwerk first"
    else:
        verdict = "mixed"
    best, best_sha = 0.0, ""
    for sha in sorted(el_runs):                        # sorted, so a tie always goes to the same version
        c = float(covered_share(np.isin(at, el_runs[sha]))) if len(mine) else 0.0
        if c > best:
            best, best_sha = c, sha
    rows.append((r["path"], "yes" if r["path"] in strong else "no", r["tokens"], r["el_raw"], r["el_renamed"],
                 f"{any_:.4f}", f"{el_cov:.4f}", n, el_, mw_, verdict, f"{best:.3f}",
                 (el_first[best_sha][3] if best_sha in el_first else el_files.get(best_sha, "")), best_sha))
write_tsv("direction.tsv", ["path", "strong_match", "tokens", "el_raw", "el_renamed", "shared_as_written",
                            "elekloader_first_as_written", "shared_runs", "elekloader_first_runs", "modwerk_first_runs", "order", "best_single_source",
                            "elekloader_path", "elekloader_blob"], rows)
for o in ("elekloader first", "Modwerk first", "mixed", "little shared as written"):
    print(f"  {o}: {sum(1 for r in rows if r[10] == o and r[1] == 'yes')} of the strong matches")
