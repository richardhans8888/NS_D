"""Adds the four new sites (Drown and Hidden groups) to grouping_data.sqlite, and the carbon-group label of every site."""
import math, re, sqlite3, sys
from datetime import date, timedelta
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "grouping_data.sqlite"

NEW = [  # id, name, lon, lat, event, mechanism, after window (start, end)
    ("G13", "Ruang eruption ash fall", 125.370, 2.300, "2024-04-16", "ash and pyroclastic deposits on a small island", ("2024-04-20", "2024-07-31")),
    ("G14", "Lewotobi Laki-laki eruption ash fall", 122.775, -8.542, "2024-11-03", "ash fall on forest and farmland", ("2024-11-10", "2025-03-31")),
    ("G15", "Sintang flood, West Kalimantan", 111.490, 0.070, "2021-10-25", "month-long river flood (Kapuas, Melawi)", ("2021-11-01", "2022-03-31")),
    ("G16", "South Kalimantan flood (Barito)", 115.350, -2.550, "2021-01-14", "large river flood", ("2021-01-20", "2021-06-30")),
]

GROUP = {  # carbon group of every site: Burn, Break, Drown & dry, Hidden, Human clearing (reference)
    "B01": "Burn", "B03": "Burn", "B04": "Burn",
    "B02": "Break", "B10": "Break", "B11": "Break", "B12": "Break",
    "B05": "Human clearing", "B06": "Human clearing", "B07": "Human clearing", "B08": "Human clearing", "B09": "Human clearing",
    "G13": "Hidden", "G14": "Hidden", "G15": "Drown & dry", "G16": "Drown & dry",
}
HOW = {"Burn": "heat kills trees and part of the wood burns", "Break": "trees snapped, flattened, buried or washed away, not burned",
       "Drown & dry": "trees stand in water or drought for weeks; some die later", "Hidden": "ash, haze or cloud changes the picture, not the trees",
       "Human clearing": "people clear the forest (reference, not a disaster)"}
WHEN = {"Burn": "part now, rest rots over years", "Break": "rots over 5-30 years", "Drown & dry": "slowly, months to years",
        "Hidden": "never (no carbon lost)", "Human clearing": "part now (burning), rest over years"}


def box(lon, lat, half_km):
    dlat = half_km / 111.32
    dlon = dlat / math.cos(math.radians(lat))
    return round(lon - dlon, 5), round(lat - dlat, 5), round(lon + dlon, 5), round(lat + dlat, 5)


def main():
    con = sqlite3.connect(DB)
    cols = [r[1] for r in con.execute("PRAGMA table_info(cases)")]
    for cid, name, lon, lat, ev, mech, (a0, a1) in NEW:
        d = date.fromisoformat(ev)
        w, s, e, n = box(lon, lat, 40)
        cw, cs, ce, cn = box(lon, lat, 10)
        row = dict(case_id=cid, group="new: " + GROUP[cid], name=name, lon=lon, lat=lat, event=ev, mechanism=mech, box_half_km=40.0,
                   west=w, south=s, east=e, north=n, core_half_km=10.0, core_west=cw, core_south=cs, core_east=ce, core_north=cn,
                   before_start=str(d - timedelta(days=365)), before_end=str(d - timedelta(days=10)), during_start=ev,
                   during_end=str(d + timedelta(days=30)), after_start=a0, after_end=a1, control_start=str(d - timedelta(days=365)),
                   control_end=str(d - timedelta(days=335)), label_source="Hansen GFC + Sentinel-1/2 change", pre_gedi=0, in_gedi_gap=0,
                   warnings="", window_note="grouping study", slug=re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40])
        con.execute(f"INSERT OR REPLACE INTO cases ({','.join(chr(34) + c + chr(34) for c in cols)}) VALUES ({','.join('?' * len(cols))})", [row.get(c) for c in cols])
    con.execute("DROP TABLE IF EXISTS site_groups")
    con.execute("CREATE TABLE site_groups (case_id TEXT PRIMARY KEY, carbon_group TEXT, what_happens TEXT, when_carbon_reaches_air TEXT)")
    con.executemany("INSERT INTO site_groups VALUES (?,?,?,?)", [(k, g, HOW[g], WHEN[g]) for k, g in GROUP.items()])
    con.commit()
    print(con.execute("SELECT case_id, name, event FROM cases ORDER BY case_id").fetchall())


if __name__ == "__main__":
    main()
