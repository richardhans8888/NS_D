"""The go / no-go check, from the command line.

    make gedi-count                 # all 28 cases, 40 km box
    make gedi-count ARGS="--batch 1"       # cases 1-10 only (same batches as the JS)
    make gedi-count ARGS="--box-km 60"     # bigger box
    make gedi-count ARGS="--refresh"       # ignore the cache

Writes outputs/gedi_counts_box<KM>.csv, ranked by footprint count.
"""
from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import analysis, config, ee_client
from . import cases as C


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", default="all", choices=["1", "2", "3", "all"])
    ap.add_argument("--box-km", type=float, default=config.BOX_KM_DEFAULT)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--cases", help="comma-separated ids, e.g. A01,B03")
    a = ap.parse_args()

    st = ee_client.init()
    if not st["ok"]:
        print("Earth Engine is not connected:\n ", st["error"])
        if h := ee_client.hint(st["error"]):
            print("\nFix:", h)
        return 1
    print(f"Connected to Earth Engine as {st['mode']} · project {st['project']}")

    if a.cases:
        todo = [C.get(x.strip()) for x in a.cases.split(",")]
    elif a.batch == "all":
        todo = C.CASES
    else:
        todo = C.batch(int(a.batch))
    print(f"Counting GEDI footprints for {len(todo)} cases · box {a.box_km * 2:g} x {a.box_km * 2:g} km\n")

    rows, failed = [], []
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futs = {pool.submit(analysis.footprint_stats, c, a.box_km, a.refresh): c for c in todo}
        for f in as_completed(futs):
            c = futs[f]
            try:
                r = f.result()
                rows.append(r)
                print(f"  {c.id}  {r['footprints']:>9,}  {r['tier']:<9}  {c.name}  ({r['seconds']}s)")
            except Exception as e:  # noqa: BLE001
                failed.append(c.id)
                print(f"  {c.id}  FAILED  {c.name}: {str(e)[:160]}")

    rows.sort(key=lambda r: (r["type"], -r["footprints"]))
    out = config.OUTPUT_DIR / f"gedi_counts_box{a.box_km:g}.csv"
    cols = ["case", "type", "name", "box_km", "footprints", "footprints_pre_event",
            "footprints_post_event", "mean_agbd_mg_ha", "tier", "advice", "label_source", "warnings"]
    # merge with rows already in the file from other batches
    existing = {}
    if out.exists():
        with out.open() as fh:
            existing = {r["case"]: r for r in csv.DictReader(fh)}
    for r in rows:
        existing[r["case"]] = {
            **{k: r.get(k) for k in cols if k in r},
            "label_source": r["flags"]["label_source"],
            "warnings": " | ".join(r["flags"]["warnings"]),
        }
    merged = sorted(existing.values(), key=lambda r: (r["type"], -int(r["footprints"] or 0)))
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(merged)

    print(f"\nSaved {len(merged)} cases → {out}")
    if failed:
        print("Failed:", ", ".join(failed), "— re-run with --cases", ",".join(failed))
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
