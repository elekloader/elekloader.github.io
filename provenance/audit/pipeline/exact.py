# SPDX-License-Identifier: GPL-3.0-or-later
"""Step 1: byte-identical files.

    python exact.py WORK

Git names every file version by a hash of its bytes, so a hash present in both histories is a byte-identical file.
Lists every file version reachable from the pinned refs of Modwerk and of elekloader (and digikit), intersects them,
and for each shared one records its size, where it sits on Modwerk main today, and the first commit that holds it on
each side. Commit times are compared as instants and written in UTC; the order shows which project had it first.

Writes results/exact-copies.tsv (elekloader) and results/exact-copies-digikit.tsv.
"""
import sys

from common import MODWERK_MAIN, audit_refs, first_seen, objects, order, tree, utc, write_tsv

WORK = sys.argv[1]
MW, EL, DK = f"{WORK}/modwerk", f"{WORK}/elekloader", f"{WORK}/digikit"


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
def span(hours):
    """A lead time for the summary line: hours under two days, whole days above."""
    return f"{hours:.1f} hours" if hours < 48 else f"{hours / 24:.0f} days"


mw_objs = objects(MW, mw_refs)
mw_first = first_seen(MW, mw_refs)[0]
on_main = {}
for path, sha in tree(MW, MODWERK_MAIN).items():
    on_main.setdefault(sha, []).append(path)

for name, repo, refs in (("elekloader", EL, el_refs), ("digikit", DK, dk_refs)):
    other = objects(repo, refs)
    shared = sorted(set(mw_objs) & set(other))
    blob_sizes = sizes(MW, shared)
    ot_first = first_seen(repo, refs)[0]
    rows = []
    for sha in shared:
        if sha not in blob_sizes:
            continue                     # trees, not files
        m, o = mw_first.get(sha), ot_first.get(sha)
        here = on_main.get(sha, [])
        which = order(o and o[0], m and m[0], "elsewhere")
        lead = f"{(m[0] - o[0]) / 3600:.1f}" if m and o else ""
        rows.append((sha, blob_sizes[sha], "yes" if here else "no", len(here),
                     here[0] if here else mw_objs[sha],
                     utc(m[0]) if m else "", m[1][:9] if m else "", m[2] if m else "",
                     o[3] if o else other[sha], utc(o[0]) if o else "", o[1][:9] if o else "", o[2] if o else "",
                     which, lead))
    rows.sort(key=lambda r: (r[2] != "yes", r[4]))
    write_tsv("exact-copies.tsv" if name == "elekloader" else "exact-copies-digikit.tsv",
              ["blob", "bytes", "on_modwerk_main", "copies_on_main", "modwerk_path", "modwerk_first_utc", "modwerk_commit",
               "modwerk_author", f"{name}_path", f"{name}_first_utc", f"{name}_commit", f"{name}_author", "order", "hours_before_modwerk"], rows)
    big = [r for r in rows if r[1] >= 300]
    lead = sorted(float(r[13]) for r in big if r[12] == "elsewhere first")
    print(f"{name}: {len(rows)} byte-identical files ({len(big)} of 300 bytes or more), "
          f"{sum(1 for r in rows if r[2] == 'yes')} still on Modwerk main; "
          f"{len(lead)} of the 300-byte ones were in {name} first"
          + (f", by {span(lead[0])} to {span(lead[-1])}" if len(lead) > 1 else f", by {span(lead[0])}" if lead else ""))
