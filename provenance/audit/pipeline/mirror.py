# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 8: the same test the other way.

    python mirror.py WORK

Step 3 asks where the code Modwerk shares with elekloader was committed first. This asks the same of elekloader: for
every code file on elekloader's main branch (the commit pinned in inputs/elekloader-refs.txt), the share of its tokens
inside a run of 12 tokens, as written, that Modwerk's history also holds, and how many of those shared runs each side
committed first (the earliest commit, on any pinned ref, of any code file version holding the run).

For files where Modwerk committed at least three quarters of the shared runs first, it then looks for credit the same
way step 5 does: Modwerk, its repository or its authors named in the first 15 lines. Any mention counts, as any
mention of an elekloader core counts in step 5; a second column says whether an author or the repository is named.

As in step 3, a run dated to one side was not necessarily taken from it: several authors write for both projects.

Writes results/mirror.tsv.
"""
import os
import re
import sys

import numpy as np

from common import (INPUTS, K, audit_refs, cat_blobs, covered_share, ext_of, first_seen, is_code, is_test, objects,
                    readable, run_hashes, token_ids, tokens, tree, write_tsv)

WORK = sys.argv[1]
MW, EL = f"{WORK}/modwerk", f"{WORK}/elekloader"
MIN_TOKENS, MIN_SHARED, MAJORITY, NEVER = 150, 0.10, 0.75, 2 ** 62
main = next(line.split()[0] for line in open(os.path.join(INPUTS, "elekloader-refs.txt"), encoding="utf-8")
            if line.split()[1:2] == ["refs/heads/main"])

files = sorted((p, s) for p, s in tree(EL, main).items() if is_code(p))
runs, heads = {}, {}
for (path, _), (_, data) in zip(files, cat_blobs(EL, [s for _, s in files])):
    text = readable(data)
    if text is not None:
        runs[path] = run_hashes(token_ids(tokens(text, ext_of(path))[0]))
        heads[path] = text.splitlines()[:15]
wanted = np.unique(np.concatenate([h for h in runs.values() if len(h)]))


def earliest(repo):
    refs = audit_refs(repo)
    versions = {sha: path for sha, path in objects(repo, refs).items() if is_code(path)}
    first = first_seen(repo, refs)[0]
    when = np.full(len(wanted), NEVER, np.int64)
    for sha, data in cat_blobs(repo, list(versions)):
        text = readable(data)
        if text is None or sha not in first:
            continue
        h = np.unique(run_hashes(token_ids(tokens(text, ext_of(versions[sha]))[0])))
        at = np.searchsorted(wanted, h)
        at[at >= len(wanted)] = 0
        at = at[wanted[at] == h]
        if len(at):
            np.minimum.at(when, at, first[sha][0])
    return when


mw_when, el_when = earliest(MW), earliest(EL)
credit = re.compile(r"\bmodwerk\b|github\.com/repeat98|repeat98|npp1993|stigmagit|Jannik|sumedho|Claptom|Dylan Thomas",
                    re.I)
author = re.compile(r"github\.com/repeat98|repeat98|npp1993|stigmagit|Jannik|sumedho|Claptom|Dylan Thomas", re.I)
rows, total, shared_tokens = [], 0, 0.0
for path, mine in runs.items():
    n_tokens = len(mine) + K - 1 if len(mine) else 0
    if not n_tokens:
        continue
    at = np.searchsorted(wanted, mine)
    theirs, ours = mw_when[at], el_when[at]
    shared = theirs < NEVER
    cov, n, mw_, el_ = (covered_share(shared), int(shared.sum()), int((shared & (theirs < ours)).sum()),
                        int((shared & (ours < theirs)).sum()))
    total += n_tokens
    shared_tokens += cov * n_tokens
    if cov < MIN_SHARED:
        verdict = "little shared as written"
    elif mw_ >= MAJORITY * n:
        verdict = "Modwerk first"
    elif el_ >= MAJORITY * n:
        verdict = "elekloader first"
    else:
        verdict = "mixed"
    hit = next((l.strip() for l in heads[path] if credit.search(l)), "")
    rows.append((path, "yes" if is_test(path) else "no", n_tokens, f"{cov:.4f}", n, mw_, el_, verdict,
                 "yes" if hit else "no", "yes" if any(author.search(l) for l in heads[path]) else "no", hit[:160]))
write_tsv("mirror.tsv", ["path", "test_file", "tokens", "shared_as_written", "shared_runs", "modwerk_first_runs",
                         "elekloader_first_runs", "order", "names_modwerk", "names_modwerk_author", "line"], rows)

print(f"elekloader main {main[:7]}: {len(rows)} code files, {total:,} tokens, {shared_tokens / total:.1%} shared with "
      f"Modwerk's history as written")
all_runs = sum(r[4] for r in rows)
print(f"  shared runs: {all_runs:,}; elekloader committed {sum(r[6] for r in rows) / all_runs:.0%} first, "
      f"Modwerk {sum(r[5] for r in rows) / all_runs:.0%}")
big = [r for r in rows if r[1] == "no" and r[2] >= MIN_TOKENS]
for verdict in ("elekloader first", "Modwerk first", "mixed", "little shared as written"):
    print(f"  {verdict}: {sum(1 for r in big if r[7] == verdict)} files of {MIN_TOKENS} tokens or more, tests left out")
mw = [r for r in big if r[7] == "Modwerk first"]
print(f"  of the {len(mw)} 'Modwerk first' files ({sum(r[2] for r in mw):,} tokens), "
      f"{sum(1 for r in mw if r[8] == 'yes')} name Modwerk in the first 15 lines "
      f"({sum(r[2] for r in mw if r[8] == 'yes'):,} tokens), {sum(1 for r in mw if r[9] == 'yes')} of them an author "
      f"or the repository ({sum(r[2] for r in mw if r[9] == 'yes'):,} tokens)")
