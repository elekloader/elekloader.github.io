# SPDX-License-Identifier: GPL-3.0-or-later
"""Steps 5 and 6: Modwerk's own import records, credit in the files, and the package authors.

    python records.py WORK

1. Import records. Modwerk's sdk/imports/core-*.json files each name an elekloader commit and list the files copied
   from it, with a SHA-256 for each. For every such record (those on main, and the one for 3d7c2e3 that was later
   deleted), three things are checked per file:
     - the file at the commit that added the record has the recorded SHA-256;
     - the file at the named elekloader commit is the same file version (same git object id);
     - how much of it is left on main today: the share of today's code lines found, in order, in the imported file
       (difflib, comments and blank lines removed).
   Writes results/import-record.tsv.
2. Credit in the files. For every file in a "relabelled" component, the first 15 lines are searched for elekloader or
   the original authors. Writes results/credit-headers.tsv.
3. Package authors. For each core's mod.json, every change to its "author" field on main, with commit and date (UTC).
   Writes results/package-authors.tsv.
"""
import difflib
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

from common import HERE, MODWERK_MAIN, ext_of, git, is_test, read_tsv, strip_comments, tree, utc, write_tsv

WORK = sys.argv[1]
MW, EL = f"{WORK}/modwerk", f"{WORK}/elekloader"
DELETED_RECORDS = [("4801e991a5c8e2702b5cad2e3a012bdebd368218", "sdk/imports/core-dt2-source-3d7c2e3.json")]


def show(repo, rev, path):
    r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def blob_id(repo, rev, path):
    r = subprocess.run(["git", "-C", repo, "rev-parse", "-q", "--verify", f"{rev}:{path}"], capture_output=True,
                       text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def code_lines(data, path):
    text = strip_comments(data.decode("utf-8", "replace"), ext_of(path))
    return [" ".join(l.split()) for l in text.splitlines() if l.strip()]


# 1. the import records
main_tree = tree(MW, MODWERK_MAIN)
records = [(MODWERK_MAIN, p) for p in sorted(main_tree) if re.match(r"sdk/imports/core-[^/]*\.json$", p)]
rows = []
for at, record_path in records + DELETED_RECORDS:
    record = json.loads(show(MW, at, record_path))
    added = git(MW, "log", "--diff-filter=A", "--format=%H", at, "--", record_path).split()[-1]
    rev = record["revision"]
    have_rev = subprocess.run(["git", "-C", EL, "cat-file", "-e", rev + "^{commit}"],
                              capture_output=True).returncode == 0
    for f in record["files"]:
        then, now = show(MW, added, f["to"]), show(MW, MODWERK_MAIN, f["to"])
        ok = then is not None and hashlib.sha256(then).hexdigest() == f["sha256"]
        theirs = blob_id(EL, rev, f["from"]) if have_rev else None
        same = "commit not in the snapshot" if not have_rev else (
            "yes" if theirs and theirs == blob_id(MW, added, f["to"]) else "NO")
        if then is not None and now is not None and f["to"].endswith((".s", ".c", ".h")):
            a, b = code_lines(now, f["to"]), code_lines(then, f["to"])
            kept = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
            kept = f"{kept / max(1, len(a)):.4f}"
        else:
            kept = ""
        rows.append((os.path.basename(record_path), record["repository"], rev, f["from"], added[:9], f["to"],
                     f["sha256"], "match" if ok else "MISMATCH", same, "yes" if now is not None else "no", kept))
write_tsv("import-record.tsv", ["record", "source_repository", "source_commit", "source_path", "import_commit",
                                "modwerk_path", "recorded_sha256", "file_at_import_commit",
                                "same_file_at_source_commit", "on_main_today", "code_lines_kept_in_order"], rows)
for name in sorted({r[0] for r in rows}):
    mine = [r for r in rows if r[0] == name]
    print(f"  {name}: {sum(1 for r in mine if r[7] == 'match')} of {len(mine)} recorded hashes match Modwerk's "
          f"files at {mine[0][4]}; {sum(1 for r in mine if r[8] == 'yes')} of {len(mine)} are the same file "
          f"version at elekloader {mine[0][2][:7]}")

# 2. credit in the files
spec = json.load(open(os.path.join(HERE, "components.json"), encoding="utf-8"))
credit = re.compile(r"(?<![\w.])elekloader(?![\w(]).*\b(by|from|port|derived|adapted|based)|github\.com/(irpina|elekloader)|irpina|"
                    r"Iced-Cream|toonst|drumkilla|durchgemacht|core-ot|core-ar2 0\.|core-dt2 1\.|core-mc 0\.", re.I)
scored = {r["path"]: r["blob"] for r in read_tsv("scores.tsv")}
rows = []
for comp in spec["components"]:
    if comp["kind"] != "relabelled":
        continue
    for path in sorted(p for p in scored if any(fnmatch.fnmatchcase(p, g) for g in comp["paths"]) and not is_test(p)):
        head = (show(MW, MODWERK_MAIN, path) or b"").decode("utf-8", "replace").splitlines()[:15]
        hit = next((l.strip() for l in head if credit.search(l)), "")
        rows.append((comp["id"], path, scored[path], "yes" if hit else "no", hit[:160]))
write_tsv("credit-headers.tsv", ["component", "path", "blob", "credits_origin", "line"], rows)
print(f"credit in file headers: {sum(1 for r in rows if r[3] == 'yes')} of {len(rows)} relabelled file paths "
      f"({len({r[2] for r in rows})} distinct files)")

# 3. package authors
rows = []
for path in ["sdk/machines/analog-four-mkii/elekloader/core-a4/mod.json",
             "sdk/machines/analog-rytm-mkii/elekloader/core-ar2/mod.json",
             "sdk/machines/digitakt-ii/elekloader/core-dt2/mod.json",
             "sdk/machines/model-cycles/elekloader/core-mc/mod.json",
             "sdk/machines/octatrack/elekloader/core/mod.json"]:
    log = git(MW, "log", "--reverse", "-p", "--format=@@ %H|%ct|%an", MODWERK_MAIN, "--", path)
    commit, before = None, None
    for line in log.splitlines():
        if line.startswith("@@ ") and "|" in line:
            commit = line[3:].split("|")
        m = re.match(r'^([-+]).*"author":\s*"([^"]*)"', line)
        if m and commit:
            if m.group(1) == "-":
                before = m.group(2)
            else:
                rows.append((path, utc(commit[1]), commit[0], commit[2], before or "", m.group(2)))
                before = None
write_tsv("package-authors.tsv", ["mod_json", "date_utc", "commit", "committed_as", "author_before", "author_after"],
          rows)
for r in rows:
    print(f"  {r[1]} {r[2][:9]} {r[0].split('/')[2]}: {r[4] or '(new)'} -> {r[5]}")
