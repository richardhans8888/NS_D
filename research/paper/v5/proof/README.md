# Proof notebook: NusaCarbon paper v5

`proof_all_results.ipynb` recomputes every number in the paper from the raw cell data in
`research/grouping/data` and checks each one against the paper (PASS / FAIL, summary at the bottom).

Run it from this folder:

    pip install -r requirements.txt
    jupyter notebook proof_all_results.ipynb      # or open it in VS Code, then "Run All"

- `RETRAIN = True` (default) retrains every model from scratch: about 20 minutes on 2 cores, faster on a laptop.
- `RETRAIN = False` uses the saved out-of-fold predictions in `data/`: a few minutes.

`data/` holds the MODIS and Sentinel-1 footprint inputs, the saved predictions, and the run tables
for the parts that are not re-run here (12-classifier comparison, block and label sensitivity, transport scenario).
