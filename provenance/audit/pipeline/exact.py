# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 1: byte-identical files.

    python exact.py WORK

Git names every file version by a hash of its bytes, so a hash present in both histories is a byte-identical file.
Lists every file version reachable from the pinned refs of Modwerk and of elekloader (and digikit), intersects them,
and for each shared one records its size, where it sits on Modwerk main today, and the first commit that holds it on
each side (date order shows which project had it first).

Writes results/exact-copies.tsv (elekloader) and results/exact-copies-digikit.tsv.
"""
import sys

from common import MODWERK_MAIN, audit_refs, objects, tree, write_tsv

WORK = sys.argv[1]
MW, EL, DK = f"{WORK}/modwerk", f"{WORK}/elekloader", f"{WORK}/digikit"


def first_seen(repo, revs):
    """{blob: (date, commit, author, path)} for the earliest commit (by commit date) that introduces each blob."""
    import subprocess
    log = subprocess.run(["git", "-C", repo, "log", "--stdin", "--raw", "--no-abbrev", "--no-renames",
                          "--date=format:%Y-%m-%d %H:%M", "--format=C %cd|%h|%an"],
                         input="\n".join(revs) + "\n", capture_output=True, text=True, encoding="utf-8",
                         errors="replace").stdout
    first, cur = {}, None
    for line in log.splitlines():
        if line.startswith("C "):
            cur = line[2:].split("|", 2)
        elif line.startswith(":"):
            meta, path = line.split("\t", 1)
            new = meta.split()[3]
            if new != "0" * 40:
                seen = first.get(new)
                if seen is None or cur[0] < seen[0]:
                    first[new] = (cur[0], cur[1], cur[2], path)
    return first


def sizes(repo, shas):
    import subprocess
    r = subprocess.run(["git", "-C", repo, "cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
                       input="\n".join(shas) + "\n", capture_output=True, text=True)
    res = {}
    for line in r.stdout.splitlines():
        sha, kind, size = line.split()
        if kind == "blob":
            res[sha] = int(size)
    return res


mw_refs, el_refs, dk_refs = audit_refs(MW), audit_refs(EL), audit_refs(DK)
mw_objs = objects(MW, mw_refs)
mw_first = first_seen(MW, mw_refs)
on_main = {}
for path, sha in tree(MW, MODWERK_MAIN).items():
    on_main.setdefault(sha, []).append(path)

for name, repo, refs in (("elekloader", EL, el_refs), ("digikit", DK, dk_refs)):
    other = objects(repo, refs)
    shared = sorted(set(mw_objs) & set(other))
    blob_sizes = sizes(MW, shared)
    ot_first = first_seen(repo, refs)
    rows = []
    for sha in shared:
        if sha not in blob_sizes:
            continue                     # trees, not files
        m, o = mw_first.get(sha, ("?",) * 4), ot_first.get(sha, ("?",) * 4)
        here = on_main.get(sha, [])
        rows.append((sha, blob_sizes[sha], "yes" if here else "no", len(here),
                     here[0] if here else mw_objs[sha], m[0], m[1], m[2],
                     o[3] if o[3] != "?" else other[sha], o[0], o[1], o[2],
                     "elsewhere first" if o[0] < m[0] else ("Modwerk first" if m[0] < o[0] else "same time")))
    rows.sort(key=lambda r: (r[2] != "yes", r[4]))
    write_tsv("exact-copies.tsv" if name == "elekloader" else "exact-copies-digikit.tsv",
              ["blob", "bytes", "on_modwerk_main", "copies_on_main", "modwerk_path", "modwerk_first", "modwerk_commit",
               "modwerk_author", f"{name}_path", f"{name}_first", f"{name}_commit", f"{name}_author", "order"], rows)
    big = [r for r in rows if r[1] >= 300]
    print(f"{name}: {len(rows)} byte-identical files ({len(big)} of 300 bytes or more), "
          f"{sum(1 for r in rows if r[2] == 'yes')} still on Modwerk main; "
          f"{sum(1 for r in big if r[12] == 'elsewhere first')} of the 300-byte ones were in {name} first")
