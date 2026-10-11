"""Shared settings for the CNN: inputs, classes, regions, paths."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
MODEL_DIR = ROOT / "models"
for _d in (DATA_DIR, MODEL_DIR):
    try:
        _d.mkdir(exist_ok=True)
    except OSError:      # read-only filesystem (serverless)
        pass

PATCH = 128            # pixels per side
RES_M = 10             # Sentinel-2 native resolution

# 14 input channels: 10 Sentinel-2 bands (reflectance 0-1), NDVI, NDWI, Sentinel-1 VV and VH (dB)
S2_BANDS = ["B2", "B3", "B4", "B5", "B6", "B7", "B8", "B8A", "B11", "B12"]
CHANNELS = S2_BANDS + ["NDVI", "NDWI", "VV", "VH"]
IN_CH = len(CHANNELS)

# Dynamic World classes (Brown et al. 2022): the segmentation labels
CLASSES = ["water", "trees", "grass", "flooded_vegetation", "crops", "shrub_and_scrub", "built", "bare", "snow_and_ice"]
CLASS_COLORS = ["#419bdf", "#397d49", "#88b053", "#7a87c6", "#e49635", "#dfc35a", "#c4281b", "#a59b8f", "#b39fe1"]
N_CLASSES = len(CLASSES)
GREEN = [1, 2, 3, 4, 5]
IGNORE = 255

AGBD_SCALE = 300.0     # Mg/ha -> network target scale

# Sampling regions (lon_min, lat_min, lon_max, lat_max). Sulawesi is held out for validation and
# Papua for the final test, so the reported accuracy is on regions the network never saw.
REGIONS = {
    "sumatra":    ([95.0, -6.0, 106.0, 5.8], "train"),
    "kalimantan": ([108.8, -4.2, 119.0, 4.3], "train"),
    "java_bali":  ([105.2, -8.8, 116.0, -5.9], "train"),
    "nusa_tenggara": ([116.0, -10.5, 125.0, -8.0], "train"),
    "maluku":     ([125.5, -8.3, 131.0, 2.5], "train"),
    "sulawesi":   ([118.8, -5.7, 125.2, 1.8], "val"),
    "papua":      ([131.0, -9.0, 141.0, -0.5], "test"),
}

YEAR_WINDOW = ("2023-01-01", "2024-01-01")   # composite and label year (GEDI L4A ends 2023 in the public archive)
