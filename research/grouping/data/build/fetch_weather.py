"""Daily weather 2015-2024 at every site (NASA POWER, no login): rain, temperature, humidity, wind, soil wetness.
Used to see drought (Drown & dry), the rain behind floods and landslides, and the dry spells behind fires.
Output: table 'power_daily' in grouping_data.sqlite."""
import json, sqlite3, sys, time, urllib.request
from pathlib import Path
import pandas as pd

DB = Path(__file__).resolve().parents[1] / "grouping_data.sqlite"
URL = ("https://power.larc.nasa.gov/api/temporal/daily/point?parameters=PRECTOTCORR,T2M,T2M_MAX,RH2M,WS10M,GWETROOT"
       "&community=AG&longitude={lon}&latitude={lat}&start=20150101&end=20241231&format=JSON")

def main():
    con = sqlite3.connect(DB)
    cases = pd.read_sql("SELECT case_id, lon, lat FROM cases", con)
    frames = []
    for c in cases.itertuples():
        for k in range(3):
            try:
                with urllib.request.urlopen(URL.format(lon=c.lon, lat=c.lat), timeout=120) as r:
                    p = json.load(r)["properties"]["parameter"]
                break
            except Exception as e:  # noqa: BLE001
                print(c.case_id, "retry", e); time.sleep(5)
        else:
            continue
        df = pd.DataFrame(p); df.index.name = "date"; df = df.reset_index()
        df["date"] = pd.to_datetime(df["date"], format="%Y%m%d").dt.strftime("%Y-%m-%d")
        df = df.replace(-999.0, None).rename(columns={"PRECTOTCORR": "rain_mm", "T2M": "temp_c", "T2M_MAX": "temp_max_c", "RH2M": "humidity_pct",
                                                     "WS10M": "wind_ms", "GWETROOT": "root_soil_wetness_0_1"})
        df.insert(0, "case_id", c.case_id)
        frames.append(df); print(c.case_id, len(df), flush=True)
    out = pd.concat(frames)
    out.to_sql("power_daily", con, if_exists="replace", index=False)
    con.execute("INSERT OR REPLACE INTO sources VALUES ('power_daily','ALL',?, 'NASA POWER daily API (power.larc.nasa.gov)', "
                "'site point, 2015-2024, MERRA-2 based', 'NASA Langley Research Center POWER Project', datetime('now'))", (len(out),))
    con.commit(); print("rows", len(out))

if __name__ == "__main__":
    main()
