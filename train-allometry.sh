#!/usr/bin/env bash
# Crown -> whole-tree models (the "tree from its crown" part of the research).
#   1. Checks the crown segmentation on synthetic forests        -> backend/ml/models/segmentation_bench.json
#   2. Trains regression / ANN / SVM / random forest on measured trees (Tallo database) to predict stem diameter
#      from crown diameter + height, tested on sites held out     -> backend/ml/models/allometry_metrics.json
#      The best model the app can run is saved and used for every tree from then on -> allometry_best.json
# Before step 2, download Tallo.csv (49 MB) from https://zenodo.org/records/6637599 and put it in backend/ml/data/
#   bash train-allometry.sh            tropical Asia and Australasia only (the default for Indonesia)
#   bash train-allometry.sh --all      every angiosperm in Tallo
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Run bash setup.sh first."; exit 1; }
.venv/bin/pip install --quiet "numpy>=1.26" "scikit-learn>=1.4"
cd backend
echo "== 1/2 Crown segmentation benchmark (synthetic forests, known truth)"
../.venv/bin/python -m ml.segmentation_bench
if [ ! -f ml/data/Tallo.csv ]; then
  for f in "$HOME/Downloads/Tallo.csv" ../Tallo.csv; do [ -f "$f" ] && { mkdir -p ml/data; cp "$f" ml/data/Tallo.csv; echo "Copied $f"; break; }; done
fi
if [ ! -f ml/data/Tallo.csv ]; then
  echo; echo "Step 2 needs Tallo.csv: download it from https://zenodo.org/records/6637599 (49 MB) into backend/ml/data/ or ~/Downloads, then run this again."
  exit 0
fi
echo "== 2/2 Crown + height -> stem diameter: regression vs ANN vs SVM vs RF on measured trees"
../.venv/bin/python -W ignore -m ml.allometry_ml "$@"
echo "Done. Restart the app (bash run.sh): every tree now uses the trained model."
