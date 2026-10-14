#!/usr/bin/env bash
# Crown -> whole-tree models (RQ2):
#   1. crown segmentation checked on synthetic forests            -> backend/ml/models/segmentation_bench.json
#   2. regression / ANN / SVM / random forest trained on measured trees (Tallo) to predict stem diameter from crown
#      diameter + height, tested on held-out sites                 -> allometry_metrics.json, allometry_best.json
# Step 2 needs Tallo.csv (49 MB, https://zenodo.org/records/6637599) in backend/ml/data/ or ~/Downloads.
#   train-allometry.sh          tropical Asia and Australasia (the default for Indonesia)
#   train-allometry.sh --all    every angiosperm in Tallo
. "$(dirname "$0")/../lib.sh"
need_venv
need_pkg sklearn "numpy>=1.26" "scikit-learn>=1.4"
cd "$ROOT/backend"
step "1/2 Crown segmentation benchmark (synthetic forests, known truth)"
"$PY" -m ml.segmentation_bench
if [ ! -f ml/data/Tallo.csv ]; then
  for f in "$HOME/Downloads/Tallo.csv" ../Tallo.csv; do [ -f "$f" ] && { mkdir -p ml/data; cp "$f" ml/data/Tallo.csv; echo "Copied $f"; break; }; done
fi
if [ ! -f ml/data/Tallo.csv ]; then
  echo; echo "Step 2 needs Tallo.csv: download it from https://zenodo.org/records/6637599 into backend/ml/data/ or ~/Downloads, then run this again."
  exit 0
fi
step "2/2 Crown + height -> stem diameter: regression vs ANN vs SVM vs RF on measured trees"
"$PY" -W ignore -m ml.allometry_ml "$@"
done_msg "Done. Restart the app (make run): every tree now uses the trained model."
