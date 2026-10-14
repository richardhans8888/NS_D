"""Builds the research notebooks: one per disaster (research/notebooks/<ID>_<name>.ipynb) and an all-cases benchmark
(research/notebooks/00_all_cases.ipynb). All read the one data file research/nusacarbon_data.sqlite.

    python research/scripts/make_notebooks.py               write them
    python research/scripts/make_notebooks.py --execute     write and run them (cases first, then the all-cases notebook)
    python research/scripts/make_notebooks.py B10 --execute only this case
"""
from __future__ import annotations

import sys
from pathlib import Path

import nbformat as nbf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RESEARCH, cases  # noqa: E402

OUT = RESEARCH / "notebooks"
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
SETUP = ("%matplotlib inline\n"
         "import sys\nfrom pathlib import Path\n"
         "RESEARCH = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / 'ncviz.py').exists())\n"
         "sys.path.insert(0, str(RESEARCH))\n"
         "import pandas as pd\nimport ncviz as V\nimport ncml as M\n"
         "from itables import init_notebook_mode, show\n"
         "init_notebook_mode(all_interactive=False, connected=False)\n"
         "V.setup()\n"
         "ds = V.load(RESEARCH / 'nusacarbon_data.sqlite')\n")
SHOW = "lambda d: show(d, maxBytes=0, scrollX=True, pageLength=10, lengthMenu=[10, 25, 100, 1000], classes='display compact')"


def meta(nb):
    nb["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python"}}
    return nb


def case_nb(c: dict) -> nbf.NotebookNode:
    cid = c["case_id"]
    cells = [
        md(f"# {cid} · {c['name']}\n**{c['event']}** · {c['mechanism']} · {float(c['lat']):.2f}°, {float(c['lon']):.2f}°"),
        md("## 1 · Load the datasets"),
        code(SETUP + f"case = ds['{cid}']\nV.inventory(case)"),
        md("## 2 · The full datasets\nEvery row of every dataset of this disaster: search, sort and page through them."),
        code(f"V.show_datasets(case, {SHOW})"),
        md("## 3 · Show the data"),
        code("V.visualise(case)"),
        code("df = M.table(case)\nV.show(M.data_maps(case, df))"),
        md("## 4 · Machine learning 1: where is forest carbon lost?\n"
           "Target: a 500 m cell lost at least 5 % of its standing forest in the event years. "
           "Eight standard models, our model (NusaCarbon stack) and two baselines, all tested with the same spatial cross-validation."),
        code("V.show(M.cv_map(case, df))"),
        code("M.model_table('cls')"),
        code("cls = M.benchmark_classification(df)\nM.show_table(cls['table'])"),
        code("V.show(M.benchmark_chart(cls))\nV.show(M.curves(cls))"),
        code("V.show(M.confusion(cls))\nV.show(M.importance_chart(cls, M.importance(cls)))"),
        code("V.show(M.risk_map(case, cls))\nV.show(M.carbon_check(cls))"),
        md("## 5 · Machine learning 2: how much carbon is in the forest?\n"
           "Target: ESA CCI above-ground biomass of each cell's forest. Seven standard models, our model and a baseline, same spatial cross-validation."),
        code("M.model_table('reg')"),
        code("reg = M.benchmark_regression(df)\nM.show_table(reg['table'], 'reg')"),
        code("V.show(M.regression_chart(reg))\nM.save(case, cls, reg)"),
        md("## 6 · Our model: NusaCarbon stack\n"
           "A cell's own features miss what surrounds it: forest beside a fresh clearing, on a slope steeper than its neighbours or in a "
           "fragmented patch is at more risk than the same forest inside an intact block. Our model adds 28 spatial-context features "
           "(computed from the input features of the neighbouring cells, never from their target) and combines tuned gradient boosting, "
           "extra trees, random forest and logistic regression with a logistic meta-learner. The boosting settings and the blend weights are "
           "chosen by an inner spatial cross-validation on the training blocks only, so the test blocks stay unseen."),
        code("V.show(M.custom_chart(cls, reg))"),
        md("**Ablation**: what the context features add, and what the tuned stack adds on top (out-of-fold scores)."),
        code("cls['ablation'].round(3)"),
        md("**Inside the model**, fold by fold: the meta-learner's weight for each member and the boosting setting the inner cross-validation picked."),
        code("display(cls['custom_folds'].round(3))\nreg['custom_folds'].round(3)"),
        md("## 7 · Predict where the carbon goes\n"
           "Carbon lost from the best-calibrated model (lowest Brier score), then the FORMIND carbon cycle and the wind."),
        code("m = cls['calibrated']\nV.show(V.predict(case, float(cls['table'].loc[m, 'carbon_lost_pred_t']), m))"),
    ]
    return meta(nbf.v4.new_notebook(cells=cells))


def all_nb() -> nbf.NotebookNode:
    cells = [
        md("# All 12 disasters · machine-learning benchmark\nScores written by the 12 case notebooks (run them first)."),
        code(SETUP),
        code("V.show(V.overview_map(ds.cases))"),
        code("fig, (pr, roc, r2) = M.summary_all(ds)\nV.show(fig)"),
        md("## Best model per disaster"),
        code("b = ds.tables['ml_benchmark']\n"
             "c = b[b['task'].str.startswith('where') & ~b['model'].str.startswith('Baseline')]\n"
             "r = b[b['task'].str.startswith('how') & ~b['model'].str.startswith('Baseline')]\n"
             "best = c.loc[c.groupby('case_id')['pr_auc'].idxmax(), ['case_id', 'model', 'roc_auc', 'pr_auc', 'f1', 'carbon_error_pct']]\n"
             "bestr = r.loc[r.groupby('case_id')['r2'].idxmax(), ['case_id', 'model', 'r2', 'rmse']].rename(columns={'model': 'biomass model'})\n"
             "best.merge(bestr, on='case_id').set_index('case_id').round(3)"),
        md("## Which model wins most often"),
        code("pd.DataFrame({'where carbon is lost (PR-AUC)': c.loc[c.groupby('case_id')['pr_auc'].idxmax(), 'model'].value_counts(),\n"
             "              'how much carbon (R²)': r.loc[r.groupby('case_id')['r2'].idxmax(), 'model'].value_counts()}).fillna(0).astype(int)"),
        md("## Mean score of each model over the 12 disasters"),
        code("c.groupby('model')[['roc_auc', 'pr_auc', 'f1', 'brier']].mean().sort_values('pr_auc', ascending=False).round(3)"),
        md("## Our model against the best standard model\n"
           "The best standard model is chosen per disaster after seeing its test scores, which flatters it; our model is the same recipe everywhere."),
        code("fig, gain = M.custom_summary(ds)\nV.show(fig)\ngain.round(3)"),
        md("## Ablation: where the gain comes from"),
        code("a = b[b['task'].str.startswith('ablation')]\n"
             "a.pivot_table(index='case_id', columns='model', values='pr_auc').round(3)"),
        md("## Where the carbon goes, all 12"),
        code("V.show(V.predict_summary(ds.cases))\nV.pathway_table(ds.cases)"),
    ]
    return meta(nbf.v4.new_notebook(cells=cells))


def run(nb, path):
    from nbconvert.preprocessors import ExecutePreprocessor
    ExecutePreprocessor(timeout=1800, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(path.parent)}})


def main(argv):
    OUT.mkdir(parents=True, exist_ok=True)
    only = {a.upper() for a in argv if not a.startswith("--")}
    jobs = [(OUT / f"{c['case_id']}_{c['slug']}.ipynb", case_nb(c)) for c in cases() if not only or c["case_id"] in only]
    if not only or "ALL" in only:
        jobs.append((OUT / "00_all_cases.ipynb", all_nb()))
    for path, nb in jobs:
        if "--execute" in argv:
            print("running", path.name, flush=True)
            try:
                run(nb, path)
            except Exception as e:  # noqa: BLE001
                print("  FAILED:", str(e)[-600:], flush=True)
        nbf.write(nb, path)
    print("wrote", len(jobs), "notebooks to", OUT)


if __name__ == "__main__":
    main(sys.argv[1:])
