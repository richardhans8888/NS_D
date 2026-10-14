"""Writes the grouping data out of grouping_data.sqlite into plain, clearly named files (CSV + one Parquet).

    data/01_sites/            sites.csv, carbon_groups.csv
    data/02_cells/            cells_all_sites.parquet (every cell of every site, all columns)
                              cells_<ID>_<site>.csv    (the same, one file per site, opens in Excel)
    data/03_timeseries/       hansen_loss_by_year.csv, weather_nasa_power_daily.csv, weather_era5_daily.csv
    data/04_hazard_records/   earthquakes, tsunamis, volcanoes, aftershocks, storm track (NOAA, USGS, NASA EONET)
    data/05_references/       methods_and_references.csv, recorded_benchmarks.csv (written by make_reference_tables.py)
    data/06_previous_results/ ml_benchmark_12_sites.csv (scores of the earlier risk models)
"""
import sqlite3
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1]
DB = DATA / "grouping_data.sqlite"


def tables(con):
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def main():
    con = sqlite3.connect(DB)
    have = tables(con)
    for d in ("01_sites", "02_cells", "03_timeseries", "04_hazard_records", "05_references", "06_previous_results"):
        (DATA / d).mkdir(exist_ok=True)

    sites = pd.read_sql("SELECT c.*, g.carbon_group, g.what_happens, g.when_carbon_reaches_air FROM cases c "
                        "LEFT JOIN site_groups g USING (case_id) ORDER BY case_id", con)
    sites.to_csv(DATA / "01_sites" / "sites.csv", index=False)
    import json
    coast = con.execute("SELECT content FROM documents WHERE name = 'coastlines'").fetchone()
    if coast:
        d = json.loads(coast[0])
        geoms = {"IDN": d["IDN"], **d.get("others", {})}
        fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": k}, "geometry": g} for k, g in geoms.items()]}
        (DATA / "01_sites" / "coastlines.geojson").write_text(json.dumps(fc))
    pd.read_sql("SELECT carbon_group, what_happens, when_carbon_reaches_air, COUNT(*) AS sites, GROUP_CONCAT(case_id, ' ') AS site_ids "
                "FROM site_groups GROUP BY carbon_group", con).to_csv(DATA / "01_sites" / "carbon_groups.csv", index=False)

    cells = pd.read_sql("SELECT * FROM ml_cells", con)
    if "sentinel_cells" in have:
        s = pd.read_sql("SELECT * FROM sentinel_cells", con)
        cells = cells.merge(s, on=["case_id", "row", "col"], how="left")
    cells = cells.merge(sites[["case_id", "name", "carbon_group", "event"]], on="case_id", how="left")
    cells["lost"] = (cells["loss_frac"] >= 0.05).astype(int)
    front = ["case_id", "name", "carbon_group", "event", "row", "col", "lon", "lat", "lost"]
    cells = cells[front + [c for c in cells.columns if c not in front]]
    cells.to_parquet(DATA / "02_cells" / "cells_all_sites.parquet", index=False)
    for cid, g in cells.groupby("case_id"):
        slug = sites.loc[sites.case_id == cid, "slug"].iloc[0]
        g.to_csv(DATA / "02_cells" / f"cells_{cid}_{slug}.csv", index=False)

    ts = DATA / "03_timeseries"
    pd.read_sql("SELECT * FROM hansen_loss", con).to_csv(ts / "hansen_loss_by_year.csv", index=False)
    if "power_daily" in have:
        pd.read_sql("SELECT * FROM power_daily", con).to_csv(ts / "weather_nasa_power_daily.csv", index=False)
    if "weather_daily" in have:
        pd.read_sql("SELECT * FROM weather_daily", con).to_csv(ts / "weather_era5_daily.csv", index=False)

    hz = DATA / "04_hazard_records"
    for t in ("ncei_earthquakes", "ncei_tsunamis", "ncei_volcanoes", "ncei_records", "usgs_aftershocks", "usgs_event", "storm_track"):
        if t in have:
            pd.read_sql(f'SELECT * FROM "{t}"', con).to_csv(hz / f"{t}.csv", index=False)

    if "ml_benchmark" in have:
        pd.read_sql("SELECT * FROM ml_benchmark", con).to_csv(DATA / "06_previous_results" / "ml_benchmark_12_sites.csv", index=False)
    print(f"{len(cells):,} cells, {cells.shape[1]} columns, {cells.case_id.nunique()} sites")


if __name__ == "__main__":
    main()
