# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared pieces of the provenance pipeline: git access, tokenising, 12-token run hashing and coverage.

Every script takes the work directory (where snapshot.sh cloned the three repositories) as its first argument and
writes into results/ beside this folder unless told otherwise. Nothing here needs network access: snapshot.sh does
all the fetching.
"""
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import zlib

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")  # names in the summaries are not all ASCII

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(os.path.dirname(HERE), "results")
INPUTS = os.path.join(os.path.dirname(HERE), "inputs")

# The snapshot every number on the provenance page refers to.
MODWERK_MAIN = "0c11f9533956359dfeb5d087ec0d2a0e4cdd96e3"

# Code files: C, assembly (and its .inc headers), Python, TypeScript, JavaScript, Rust.
EXT = re.compile(r"\.(py|ts|tsx|js|mjs|s|S|inc|c|h|rs)$")
SKIP_PATH = re.compile(r"(^|/)(node_modules|dist|vendor)/|\.min\.js$")
MAX_BYTES = 400_000          # larger files are generated data, not code
MAX_LINE = 3_000             # longer lines mean minified or generated
K = 12                       # run length in tokens

# Language keywords stay as they are in the "names removed" pass; every other name becomes one placeholder.
KEYWORDS = set("""if else for while return int unsigned char short long void static const struct sizeof break continue
switch case default uint8_t uint16_t uint32_t int8_t int16_t int32_t uint64_t int64_t bool true false null None True
False def class import from as in not and or is with try except finally raise yield lambda pass global self let var
function export async await new this typeof instanceof interface type extends implements enum public private readonly
undefined of fn pub mut impl use mod match struct trait where crate super Self loop move ref dyn u8 u16 u32 u64 i8 i16
i32 i64 usize isize str String Vec Option Some Ok Err Result""".split())

TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`[^`]*`|0x[0-9a-fA-F]+|\d+(?:\.\d+)?'
                   r'|[A-Za-z_%.$][A-Za-z0-9_.$]*|\S')


def ext_of(path):
    return path.rsplit(".", 1)[1] if "." in path else ""


def strip_comments(text, ext):
    """Remove comments, by language, before tokenising."""
    if ext == "py":
        text = re.sub(r"(?m)^\s*#.*$", "", text)
        text = re.sub(r'(?s)("""|\'\'\').*?\1', '""', text)               # docstrings
        text = re.sub(r"\s#[^\n\"']*$", "", text, flags=re.M)
    elif ext in ("s", "S", "inc"):
        text = re.sub(r"(?s)/\*.*?\*/", "", text)
        text = re.sub(r"(?m)(^|\s)[|;].*$", "", text)                       # GNU as (m68k/ColdFire) comments
        text = re.sub(r"(?m)^\s*#(?!\s*(include|define|if|endif|else)).*$", "", text)
    else:
        text = re.sub(r"(?s)/\*.*?\*/", "", text)
        text = re.sub(r"(?m)(?<![:\"'\\])//.*$", "", text)
    return text


def tokens(text, ext):
    """Returns (as written, names removed)."""
    raw = TOKEN.findall(strip_comments(text, ext))
    renamed = ["I" if (t[0].isalpha() or t[0] in "_$") and t not in KEYWORDS else t for t in raw]
    return raw, renamed


_ids = {}


def token_ids(toks):
    """A stable 32-bit id per token (CRC-32 of its UTF-8 bytes), so runs hash the same in every run of the pipeline."""
    return np.fromiter((_ids[t] if t in _ids else _ids.setdefault(t, zlib.crc32(t.encode("utf-8", "replace")))
                        for t in toks), dtype=np.int64, count=len(toks))


# Fixed coefficients: run i's hash is sum(token_id[i+j] * COEF[j]) mod 2^64. The twelve numbers were drawn once with
# numpy.random.default_rng(7).integers(1, 2**62, size=12) and are written out here so that no result depends on a
# numpy version.
COEF = np.array([2882744023523087011, 4137668341471484581, 3577218852397956696, 1038584849328933329,
                 1384272659328390225, 4028554210483014093, 24281931447823132, 3787247614991040951,
                 3675833940291716695, 2157969079562866248, 1397490405892749074, 1284011502497223841], dtype=np.int64)


def other_coef(k):
    """A second, unrelated set of k odd coefficients (from SHA-256), for the robustness checks."""
    return np.array([(int.from_bytes(hashlib.sha256(b"run coefficient %d" % j).digest()[:8], "big") >> 2) | 1
                     for j in range(k)], dtype=np.int64)


def run_hashes(ids, coef=COEF):
    k = len(coef)
    if len(ids) < k:
        return np.empty(0, np.int64)
    windows = np.lib.stride_tricks.sliding_window_view(ids, k)
    with np.errstate(over="ignore"):
        return windows @ coef


def hits(hashes, corpus_sorted):
    """For each run, whether it is in the sorted corpus, and where."""
    at = np.searchsorted(corpus_sorted, hashes)
    at[at >= len(corpus_sorted)] = 0
    return corpus_sorted[at] == hashes, at


def covered_share(hit, k=K):
    """Share of a file's tokens that lie inside at least one run marked as a hit."""
    if len(hit) == 0:
        return 0.0
    covered = np.zeros(len(hit) + k - 1, bool)
    for i in np.nonzero(hit)[0]:
        covered[i:i + k] = True
    return covered.mean()


def coverage(hashes, corpus_sorted, k=K):
    """Share of a file's tokens that lie inside at least one run also present in the sorted corpus."""
    if len(hashes) == 0 or len(corpus_sorted) == 0:
        return 0.0
    return covered_share(hits(hashes, corpus_sorted)[0], k)


def is_code(path):
    return bool(EXT.search(path)) and not SKIP_PATH.search(path)


def is_test(path):
    return bool(re.search(r"(^|/)tests?/|(^|/)test_[^/]*$|_test\.[a-z]+$|\.test\.[a-z]+$|(^|/)[^/]*-test\.[a-z]+$", path))


def readable(data):
    if len(data) >= MAX_BYTES:
        return None
    text = data.decode("utf-8", "replace")
    if max((len(line) for line in text.split("\n")), default=0) > MAX_LINE:
        return None
    return text


def git(repo, *args, text=True):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=text,
                       encoding="utf-8" if text else None, errors="replace" if text else None)
    if r.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed in {repo}:\n{r.stderr}")
    return r.stdout


def cat_blobs(repo, shas):
    """Yield (sha, bytes) for each object, through one git cat-file --batch."""
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def feed():
        p.stdin.write(("\n".join(shas) + "\n").encode())
        p.stdin.close()

    threading.Thread(target=feed, daemon=True).start()
    for _ in shas:
        head = p.stdout.readline().split()
        size = int(head[2])
        data = p.stdout.read(size)
        p.stdout.read(1)
        yield head[0].decode(), data
    p.wait()


def audit_refs(repo):
    """The refs snapshot.sh pinned: refs/audit/*."""
    return [line.split()[0] for line in git(repo, "for-each-ref", "--format=%(objectname)", "refs/audit/").splitlines()]


def objects(repo, revs):
    """(blob sha, a path it was seen at) for every object reachable from revs, from git rev-list --objects."""
    out = subprocess.run(["git", "-C", repo, "rev-list", "--objects", "--stdin"], input="\n".join(revs) + "\n",
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    pairs = {}
    for line in out.splitlines():
        sha, _, path = line.partition(" ")
        if path:
            pairs.setdefault(sha, path)
    return pairs


def utc(epoch):
    """Commit times are compared as seconds since 1970 and printed in UTC, whatever zone the committer used."""
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(epoch)))


def first_seen(repo, revs):
    """One walk over every commit reachable from revs. Returns two maps, each to (commit time, commit, author, path):
    by file version (blob id), the earliest commit that introduces that version; and by path, the earliest commit
    that adds or changes a file at that path. "Earliest" is by committer time. Merge commits are compared with
    their first parent, so a version first written while resolving a merge is found too."""
    log = subprocess.run(["git", "-C", repo, "log", "--stdin", "--raw", "--no-abbrev", "--no-renames",
                          "--diff-merges=first-parent", "--format=C %ct|%H|%an"],
                         input="\n".join(revs) + "\n", capture_output=True, text=True, encoding="utf-8",
                         errors="replace").stdout
    blobs, paths, cur = {}, {}, None
    for line in log.splitlines():
        if line.startswith("C "):
            t, commit, author = line[2:].split("|", 2)
            cur = (int(t), commit, author)
        elif line.startswith(":"):
            meta, path = line.split("\t", 1)
            new = meta.split()[3]
            if new == "0" * 40:
                continue
            for table, key in ((blobs, new), (paths, path)):
                seen = table.get(key)
                if seen is None or cur[0] < seen[0]:
                    table[key] = (*cur, path)
    return blobs, paths


def order(theirs, ours, name):
    """Which side's commit time is earlier; "unknown" when either is missing."""
    if theirs is None or ours is None:
        return "unknown"
    return f"{name} first" if theirs < ours else ("Modwerk first" if ours < theirs else "same time")


def tree(repo, rev):
    """{path: blob sha} of one commit."""
    files = {}
    for line in git(repo, "ls-tree", "-r", rev).splitlines():
        meta, path = line.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind == "blob":
            files[path] = sha
    return files


def write_tsv(name, header, rows):
    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, name), "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join(str(x) for x in r) + "\n")


def read_tsv(name):
    with open(os.path.join(RESULTS, name), encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        return [dict(zip(head, line.rstrip("\n").split("\t"))) for line in f]
