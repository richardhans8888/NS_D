"""Earth Engine asset IDs used by the app.

Where an ID may have changed (yearly Hansen releases, community-catalog paths),
there is a list of candidates; `resolve()` picks the first one that exists and
`python -m app.check` reports which one that was.
"""
from __future__ import annotations

import functools

import ee

GEDI_L4A = "LARSE/GEDI/GEDI04_A_002_MONTHLY"   # footprint AGBD, Mg/ha (labels)
GEDI_L4B = "LARSE/GEDI/GEDI04_B_002"           # 1 km gridded mean AGBD (fallback)
GEDI_L2A = "LARSE/GEDI/GEDI02_A_002_MONTHLY"   # relative height (structure, label QA)
S2_SR = "COPERNICUS/S2_SR_HARMONIZED"          # Sentinel-2 surface reflectance
S2_TOA = "COPERNICUS/S2_HARMONIZED"            # fallback where SR is missing (2017-2018)
CS_PLUS = "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"
S1_GRD = "COPERNICUS/S1_GRD"                   # Sentinel-1 C-band SAR, dB
PALSAR_YEARLY = "JAXA/ALOS/PALSAR/YEARLY/SAR_EPOCH"
WORLDCOVER = "ESA/WorldCover/v200"
FIRMS = "FIRMS"
CHIRPS = "UCSB-CHG/CHIRPS/DAILY"
DEM = "COPERNICUS/DEM/GLO30_2024_1"   # replaces the deprecated GLO30; same bands (DEM, EDM, FLM, HEM, WBM)

HANSEN_CANDIDATES = [                                   # newest first; the first one that exists is used
    "UMD/hansen/global_forest_change_2025_v1_13",
    "UMD/hansen/global_forest_change_2024_v1_12",
    "UMD/hansen/global_forest_change_2023_v1_11",
]
CCI_AGB_CANDIDATES = [
    "projects/sat-io/open-datasets/ESA/ESA_CCI_AGB",
    "projects/sat-io/open-datasets/ESA/ESA_CCI_AGB_100m",
]

# plantation / forest-type models (published deep-learning maps; each is optional at run time)
OIL_PALM = "BIOPAMA/GlobalOilPalm/v1"   # CNN on Sentinel-1 + Sentinel-2, 10 m, 2019: 1 industrial, 2 smallholder, 3 other
NATURAL_FOREST = "projects/nature-trace/assets/forest_typology/natural_forest_2020_v1_0_collection"  # vision transformer, B0 0-250
FDP = {k: [f"projects/forestdatapartnership/assets/{k}/model_2026a", f"projects/forestdatapartnership/assets/{k}/model_2025b",
            f"projects/forestdatapartnership/assets/{k}/model_2025a"]
       for k in ("palm", "rubber", "cocoa")}                # Forest Data Partnership commodity probabilities (0-1)

# what `check` probes, in order
PROBES = {
    "GEDI L4A (labels)": [GEDI_L4A],
    "GEDI L2A (height)": [GEDI_L2A],
    "Sentinel-2 SR": [S2_SR],
    "Sentinel-2 TOA": [S2_TOA],
    "Cloud Score+": [CS_PLUS],
    "Sentinel-1 GRD": [S1_GRD],
    "ALOS-2 PALSAR-2 yearly": [PALSAR_YEARLY],
    "ESA WorldCover": [WORLDCOVER],
    "Hansen forest change": HANSEN_CANDIDATES,
    "FIRMS active fire": [FIRMS],
    "CHIRPS rainfall": [CHIRPS],
    "Copernicus DEM": [DEM],
    "ESA CCI Biomass": CCI_AGB_CANDIDATES,
    "Oil palm map (BIOPAMA)": [OIL_PALM],
    "Natural forest 2020": [NATURAL_FOREST],
    "FDP palm probability": FDP["palm"],
    "FDP rubber probability": FDP["rubber"],
    "FDP cocoa probability": FDP["cocoa"],
    "Meta/WRI 1 m canopy height": ["projects/sat-io/open-datasets/facebook/meta-canopy-height"],
    "RADD forest alerts": ["projects/radar-wur/raddalert/v1"],
}


def exists(asset_id: str) -> dict | None:
    try:
        a = ee.data.getAsset(asset_id)
        return {"id": asset_id, "type": a.get("type")}
    except Exception:  # noqa: BLE001
        return None


@functools.lru_cache(maxsize=None)
def resolve(name: str) -> str | None:
    for cid in PROBES[name]:
        if exists(cid):
            return cid
    return None
