#!/usr/bin/env bash
# Deep-learning libraries for the U-Net (PyTorch is pinned: 2.9 keeps the eager-mode INT8 API used by ml/quantize.py).
#   install-ml.sh                PyTorch 2.9.1 + NumPy
#   install-ml.sh --deepforest   also DeepForest (tree crowns on drone / aerial RGB)
. "$(dirname "$0")/../lib.sh"
need_venv
"$PIP" install --quiet "torch==2.9.1" "numpy>=1.26"
if [ "${1:-}" = "--deepforest" ]; then "$PIP" install --quiet deepforest rasterio; fi
"$PY" -c "import torch; print('PyTorch', torch.__version__, '· Apple GPU (MPS):', torch.backends.mps.is_available(), '· INT8 engines:', torch.backends.quantized.supported_engines)"
done_msg "Next: make train-cnn"
