#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Clone the three public repositories into WORK and pin every ref the check used as refs/audit/<n>.
#
#   bash snapshot.sh WORK
#
# The manifests in ../inputs list each ref as it was on 13 December 2026: "<commit> <ref>". elekloader-refs.txt also
# lists commits that Modwerk's own import records name but that no branch reaches any more ("import-record:<file>"),
# with the repository to fetch them from when it is a fork. A ref that has moved since
# is still pinned by its recorded commit: the script fetches that commit by hash. A commit that can no longer be
# fetched (a branch deleted and garbage-collected) is reported; results that depend on it can then differ.
set -euo pipefail
WORK=${1:?usage: snapshot.sh WORK}
HERE=$(cd "$(dirname "$0")" && pwd)
INPUTS="$HERE/../inputs"
mkdir -p "$WORK"

pin() {  # pin <dir> <url> <manifest> <refspec...>
  local dir=$1 url=$2 manifest=$3; shift 3
  if [ ! -d "$WORK/$dir/.git" ]; then git init -q "$WORK/$dir"; git -C "$WORK/$dir" remote add origin "$url"; fi
  echo "fetching $url"
  git -C "$WORK/$dir" fetch -q --no-tags origin "$@"
  local n=0 missing=0
  while read -r sha ref from; do
    [ -z "$sha" ] && continue
    if ! git -C "$WORK/$dir" cat-file -e "$sha^{commit}" 2>/dev/null; then
      git -C "$WORK/$dir" fetch -q "${from:-origin}" "$sha" 2>/dev/null || true
    fi
    if git -C "$WORK/$dir" cat-file -e "$sha^{commit}" 2>/dev/null; then
      git -C "$WORK/$dir" update-ref "refs/audit/$(printf %05d $n)" "$sha"
    else
      echo "  missing: $sha $ref"; missing=$((missing+1))
    fi
    n=$((n+1))
  done < "$INPUTS/$manifest"
  echo "  $dir: $((n-missing)) of $n refs pinned"
}

pin modwerk    https://github.com/repeat98/modwerk.git       modwerk-refs.txt    '+refs/heads/*:refs/remotes/origin/*'
pin elekloader https://github.com/elekloader/elekloader.git  elekloader-refs.txt '+refs/heads/*:refs/remotes/origin/*' \
                                                                                  '+refs/tags/*:refs/tags/*' \
                                                                                  '+refs/pull/*/head:refs/remotes/pull/*'
pin digikit    https://github.com/ElekLabs/digikit.git        digikit-samples.txt '+refs/heads/*:refs/remotes/origin/*'

main=$(git -C "$WORK/modwerk" rev-parse --verify -q 0c11f9533956359dfeb5d087ec0d2a0e4cdd96e3^{commit} || true)
[ -n "$main" ] || { echo "Modwerk main 0c11f95 is not available: every number on the page refers to it"; exit 1; }
echo "snapshot ready in $WORK"
