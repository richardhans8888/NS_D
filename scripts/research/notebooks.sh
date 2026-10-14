#!/usr/bin/env bash
# Build and run the research notebooks: one per disaster (research/notebooks/<ID>_<name>.ipynb) and the all-cases
# benchmark (00_all_cases.ipynb): full datasets, charts, the machine-learning benchmark, where the carbon goes.
#   notebooks.sh           all of them (about 25 minutes)
#   notebooks.sh B10       only this disaster (then run ALL to refresh the all-cases notebook)
#   notebooks.sh --open    then open them in JupyterLab
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT"
"$PY" -c "import matplotlib, pandas, sklearn, itables, nbformat, nbconvert, ipykernel, jupyterlab" 2>/dev/null || {
  step "Installing JupyterLab, matplotlib, pandas, scikit-learn, itables (one time)"
  "$PIP" install --quiet "matplotlib>=3.8" "pandas>=2.1" "numpy>=1.26" "scikit-learn>=1.4" "itables>=2.1" nbformat nbconvert ipykernel jupyterlab
}
ARGS=(); OPEN=0
for a in "$@"; do [ "$a" = "--open" ] && OPEN=1 || ARGS+=("$a"); done
step "Running the notebooks"
MPLBACKEND=Agg "$PY" -W ignore research/scripts/make_notebooks.py ${ARGS[@]+"${ARGS[@]}"} --execute 2>&1 | grep -v IPKernelApp || true
"$ROOT/.venv/bin/jupyter" trust research/notebooks/*.ipynb >/dev/null 2>&1 || true   # lets the interactive tables run
done_msg "Done. Open them with: make notebooks-open"
[ $OPEN = 1 ] && exec "$ROOT/.venv/bin/jupyter" lab research/notebooks/ || true
