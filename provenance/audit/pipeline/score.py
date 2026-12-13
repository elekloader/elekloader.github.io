# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 2: how much of each Modwerk code file also appears in elekloader (and digikit), as written and with names removed.

    python score.py WORK

The corpus is every version of every code file reachable from the pinned elekloader refs (branches, tags and
pull-request heads), and the code files of the sampled digikit commits. Each file on Modwerk main (0c11f95) is
tokenised, every run of 12 tokens is hashed, and the file's score is the share of its tokens inside at least one run
also found anywhere in the corpus. The "names removed" pass replaces every non-keyword name with one placeholder first.

Writes results/scores.tsv: path, blob, tokens, el_raw, el_renamed, dk_raw, dk_renamed (shares, 0..1).
"""
import sys
import time

import numpy as np

from common import (MODWERK_MAIN, audit_refs, cat_blobs, coverage, ext_of, is_code, objects, readable, run_hashes,
                    token_ids, tokens, tree, write_tsv)

WORK = sys.argv[1]


def corpus(repo):
    started = time.time()
    files = {sha: path for sha, path in objects(repo, audit_refs(repo)).items() if is_code(path)}
    raw, renamed, used = [], [], 0
    for sha, data in cat_blobs(repo, list(files)):
        text = readable(data)
        if text is None:
            continue
        a, b = tokens(text, ext_of(files[sha]))
        raw.append(np.unique(run_hashes(token_ids(a))))
        renamed.append(np.unique(run_hashes(token_ids(b))))
        used += 1
    raw, renamed = np.unique(np.concatenate(raw)), np.unique(np.concatenate(renamed))
    print(f"{repo}: {used} code file versions, {len(raw):,} distinct runs, {time.time() - started:.0f} s")
    return raw, renamed


EL = corpus(f"{WORK}/elekloader")
DK = corpus(f"{WORK}/digikit")

files = sorted((path, sha) for path, sha in tree(f"{WORK}/modwerk", MODWERK_MAIN).items() if is_code(path))
rows = []
for (path, sha), (_, data) in zip(files, cat_blobs(f"{WORK}/modwerk", [s for _, s in files])):
    text = readable(data)
    if text is None:
        continue
    a, b = tokens(text, ext_of(path))
    ha, hb = run_hashes(token_ids(a)), run_hashes(token_ids(b))
    rows.append((path, sha, len(a), f"{coverage(ha, EL[0]):.4f}", f"{coverage(hb, EL[1]):.4f}",
                 f"{coverage(ha, DK[0]):.4f}", f"{coverage(hb, DK[1]):.4f}"))
write_tsv("scores.tsv", ["path", "blob", "tokens", "el_raw", "el_renamed", "dk_raw", "dk_renamed"], rows)
print(f"scored {len(rows)} code files on Modwerk main {MODWERK_MAIN[:7]}")
