# SPDX-License-Identifier: GPL-3.0-or-later
"""Steps 5 and 6: Modwerk's own import record, credit in the files, and the package authors.

    python records.py WORK

1. Import record. Modwerk's sdk/imports/core-dt2-source-0df8409.json lists the 13 files it imported from elekloader,
   each with a SHA-256. The files are recovered from the import commit (8d5ff962a) and hashed; then each is compared
   with today's file at the same path: the share of its code lines that survive in order (difflib), comments and blank
   lines removed. Writes results/import-record.tsv.
2. Credit in the files. For every file in a "relabelled" component, the first 15 lines are searched for elekloader or
   the original authors. Writes results/credit-headers.tsv.
3. Package authors. For each core's mod.json, every change to its "author" field on main, with commit and date.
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

from common import HERE, MODWERK_MAIN, ext_of, git, is_test, read_tsv, strip_comments, write_tsv

WORK = sys.argv[1]
MW = f"{WORK}/modwerk"
IMPORT_COMMIT = "8d5ff962abc585a4ac58283cf6408bd6971e84b7"
RECORD = "sdk/imports/core-dt2-source-0df8409.json"


def show(rev, path):
    r = subprocess.run(["git", "-C", MW, "show", f"{rev}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def code_lines(data, path):
    text = strip_comments(data.decode("utf-8", "replace"), ext_of(path))
    return [" ".join(l.split()) for l in text.splitlines() if l.strip()]


# 1. the import record
record = json.loads(show(MODWERK_MAIN, RECORD))
rows = []
for f in record["files"]:
    then, now = show(IMPORT_COMMIT, f["to"]), show(MODWERK_MAIN, f["to"])
    ok = then is not None and hashlib.sha256(then).hexdigest() == f["sha256"]
    if then is not None and now is not None and f["to"].endswith((".s", ".c", ".h")):
        a, b = code_lines(now, f["to"]), code_lines(then, f["to"])
        same = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
        kept = f"{same / max(1, len(a)):.4f}"
    else:
        kept = ""
    rows.append((f["from"], f["to"], f["sha256"], "match" if ok else "MISMATCH", "yes" if now else "no", kept))
write_tsv("import-record.tsv", ["elekloader_path", "modwerk_path", "recorded_sha256", "import_commit_file",
                                "on_main_today", "code_lines_kept_in_order"], rows)
print(f"import record: {sum(1 for r in rows if r[3] == 'match')} of {len(rows)} hashes match the files at "
      f"{IMPORT_COMMIT[:9]}")

# 2. credit in the files
spec = json.load(open(os.path.join(HERE, "components.json"), encoding="utf-8"))
credit = re.compile(r"(?<![\w.])elekloader(?![\w(]).*\b(by|from|port|derived|adapted|based)|github\.com/(irpina|elekloader)|irpina|"
                    r"Iced-Cream|toonst|drumkilla|durchgemacht|core-ot|core-ar2 0\.|core-dt2 1\.|core-mc 0\.", re.I)
scored = {r["path"] for r in read_tsv("scores.tsv")}
rows = []
for comp in spec["components"]:
    if comp["kind"] != "relabelled":
        continue
    for path in sorted(p for p in scored if any(fnmatch.fnmatchcase(p, g) for g in comp["paths"]) and not is_test(p)):
        head = (show(MODWERK_MAIN, path) or b"").decode("utf-8", "replace").splitlines()[:15]
        hit = next((l.strip() for l in head if credit.search(l)), "")
        rows.append((comp["id"], path, "yes" if hit else "no", hit[:160]))
write_tsv("credit-headers.tsv", ["component", "path", "credits_origin", "line"], rows)
print(f"credit in file headers: {sum(1 for r in rows if r[2] == 'yes')} of {len(rows)} relabelled files")

# 3. package authors
rows = []
for path in ["sdk/machines/analog-four-mkii/elekloader/core-a4/mod.json",
             "sdk/machines/analog-rytm-mkii/elekloader/core-ar2/mod.json",
             "sdk/machines/digitakt-ii/elekloader/core-dt2/mod.json",
             "sdk/machines/model-cycles/elekloader/core-mc/mod.json",
             "sdk/machines/octatrack/elekloader/core/mod.json"]:
    log = git(MW, "log", "--reverse", "-p", "--format=@@ %H|%cd|%an", "--date=format:%Y-%m-%d", MODWERK_MAIN,
              "--", path)
    commit, before = None, None
    for line in log.splitlines():
        if line.startswith("@@ ") and "|" in line:
            commit = line[3:].split("|")
        m = re.match(r'^([-+]).*"author":\s*"([^"]*)"', line)
        if m and commit:
            if m.group(1) == "-":
                before = m.group(2)
            else:
                rows.append((path, commit[1], commit[0], commit[2], before or "", m.group(2)))
                before = None
write_tsv("package-authors.tsv", ["mod_json", "date", "commit", "committed_as", "author_before", "author_after"], rows)
for r in rows:
    print(f"  {r[1]} {r[2][:9]} {r[0].split('/')[2]}: {r[4] or '(new)'} -> {r[5]}")
