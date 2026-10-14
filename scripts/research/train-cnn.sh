#!/usr/bin/env bash
# Build the training set from Earth Engine, train the U-Net, then run the quantization study (RQ3).
#   train-cnn.sh                about 60 patches per region (420 total), 40 epochs
#   train-cnn.sh 100 60         100 patches per region, 60 epochs
#   train-cnn.sh --skip-data    re-train on the patches already downloaded
# Results: backend/ml/models/metrics.json, quantization.csv (for the paper), unet_*.pt (used by the app)
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT/backend"
PER=${1:-60}; EPOCHS=${2:-40}
if [ "${1:-}" = "--skip-data" ]; then PER=0; EPOCHS=${2:-40}; fi
if [ "$PER" != "0" ]; then
  step "1/3 Downloading training patches from Earth Engine ($PER per region)"
  "$PY" -W ignore -m ml.data --per-region "$PER"
fi
step "2/3 Training the U-Net ($EPOCHS epochs; Sulawesi = validation, Papua = unseen test)"
"$PY" -W ignore -m ml.train --epochs "$EPOCHS"
step "3/3 Quantization study (FP32 / FP16 / INT8 dynamic / INT8 static / INT8 QAT)"
"$PY" -W ignore -m ml.quantize --qat-epochs 3
done_msg "Done. Restart the app (make run): the CNN now runs after every detection."
