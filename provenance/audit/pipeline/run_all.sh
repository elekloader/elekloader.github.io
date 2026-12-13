#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The whole check, start to finish:  bash run_all.sh WORK
#   WORK: an empty folder with room for the three clones (about 400 MB).
# Needs git 2.40 or later, Python 3.11 or later, numpy and matplotlib (requirements.txt). Takes 15–30 minutes,
# most of it cloning and reading every historical file version once.
set -euo pipefail
WORK=${1:?usage: run_all.sh WORK}
cd "$(dirname "$0")"
bash snapshot.sh "$WORK"
python exact.py "$WORK"
python score.py "$WORK"
python direction.py "$WORK"
python components.py
python records.py "$WORK"
python robustness.py "$WORK"
python mirror.py "$WORK"
python chart.py light && python chart.py dark
( cd ../results && sha256sum *.tsv > SHA256SUMS )
echo "done: compare ../results/SHA256SUMS with the published one"
