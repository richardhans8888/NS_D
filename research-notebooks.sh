#!/usr/bin/env bash
# Re-runs the research notebook research/nusacarbon_research.ipynb on the data file research/nusacarbon_data.sqlite
# (load the datasets -> show them -> predict where the carbon goes, for all 12 cases). About 3 minutes.
#   bash research-notebooks.sh          re-run it (do this after bash fetch-research.sh so the satellite figures appear)
#   bash research-notebooks.sh --open   then open it in JupyterLab
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Run bash setup.sh first."; exit 1; }
PY=.venv/bin/python
$PY -c "import matplotlib, pandas, nbformat, nbconvert, ipykernel, jupyterlab" 2>/dev/null || {
  echo "== Installing jupyterlab, matplotlib, pandas, nbconvert into .venv (one time)"
  .venv/bin/pip install --quiet "matplotlib>=3.8" "pandas>=2.1" "numpy>=1.26" nbformat nbconvert ipykernel jupyterlab
}
echo "== Running research/nusacarbon_research.ipynb"
.venv/bin/jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=1800 \
  --ExecutePreprocessor.kernel_name=python3 research/nusacarbon_research.ipynb 2>&1 | grep -v IPKernelApp || true
echo
echo "Done. Open it with:  .venv/bin/jupyter lab research/nusacarbon_research.ipynb"
if [ "${1:-}" = "--open" ]; then
  exec .venv/bin/jupyter lab research/nusacarbon_research.ipynb
fi
