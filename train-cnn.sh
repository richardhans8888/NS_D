#!/usr/bin/env bash
# Builds the training set from Earth Engine, trains the U-Net, then runs the quantization study.
#   bash train-cnn.sh                 about 60 patches per region (420 total), 40 epochs
#   bash train-cnn.sh 100 60          100 patches per region, 60 epochs
#   bash train-cnn.sh --skip-data     re-train on the patches you already downloaded
# Results: backend/ml/models/metrics.json, quantization.csv (for the paper), unet_*.pt (used by the app)
set -euo pipefail
cd "$(dirname "$0")/backend"
PY=../.venv/bin/python
PER=${1:-60}; EPOCHS=${2:-40}
if [ "${1:-}" = "--skip-data" ]; then PER=0; EPOCHS=${2:-40}; fi
if [ "$PER" != "0" ]; then
  echo "== 1/3 Downloading training patches from Earth Engine ($PER per region)"
  $PY -W ignore -m ml.data --per-region "$PER"
fi
echo "== 2/3 Training the U-Net ($EPOCHS epochs; Sulawesi = validation, Papua = unseen test)"
$PY -W ignore -m ml.train --epochs "$EPOCHS"
echo "== 3/3 Quantization study (FP32 / FP16 / INT8 dynamic / INT8 static / INT8 QAT)"
$PY -W ignore -m ml.quantize --qat-epochs 3
echo "Done. Restart the app (bash run.sh): the CNN now runs after every detection."
