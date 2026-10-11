#!/usr/bin/env bash
# Installs the deep-learning libraries for the CNN (U-Net) into the app's environment.
#   bash setup-ml.sh               PyTorch 2.9.1 + NumPy
#   bash setup-ml.sh --deepforest  also DeepForest (tree crowns on drone / aerial RGB)
# PyTorch is pinned: 2.9 still has the eager-mode INT8 quantization API used by ml/quantize.py.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Run bash setup.sh first."; exit 1; }
.venv/bin/pip install --quiet "torch==2.9.1" "numpy>=1.26"
if [ "${1:-}" = "--deepforest" ]; then .venv/bin/pip install --quiet deepforest rasterio; fi
.venv/bin/python -c "import torch; print('PyTorch', torch.__version__, '· Apple GPU (MPS):', torch.backends.mps.is_available(), '· INT8 engines:', torch.backends.quantized.supported_engines)"
echo "Next: bash train-cnn.sh"
