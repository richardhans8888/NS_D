"""One set of carbon constants for the whole system.

Every module that turns biomass into carbon, or carbon into emissions, imports from here, so the dashboard, the
live feed, the disaster footprint, the carbon flow and the report always agree. Change a value here and it changes
everywhere (and is written into each run's provenance).
"""

CARBON_FRACTION = 0.47        # t C per t dry biomass; IPCC 2006 Vol. 4 Table 4.3, tropical and subtropical forest
CO2_PER_C = 44 / 12           # molecular weight ratio
ROOT_SHOOT = 0.25             # below-ground : above-ground biomass; Huang et al. 2021 (ESSD 13:4263), forest mean (+-0.10)
COMBUSTION = 0.32             # share of the killed trees' above-ground biomass that burns; IPCC 2006 Vol. 4 Table 2.6
Z90 = 1.645                   # two-sided 90% interval
DEFAULT_AET_MM = 1300.0       # actual evapotranspiration of a wet tropical lowland, used when no climate data is reachable
TREE_D_SCALE_CM = 15.0        # stems >= 10 cm follow n(D) ~ exp(-(D - 10) / 15): mean diameter ~25 cm (reverse-J tropical stand)

# ESA WorldCover classes that hold vegetation carbon: tree, shrub, grass, crop, herbaceous wetland, mangrove, moss.
# Used for "carbon in the zone" by the live feed and the disaster footprint, so both report the same thing.
WC_VEGETATION = [10, 20, 30, 40, 90, 95, 100]
WC_TREES = [10, 95]           # tree cover and mangrove: what "forest" means in the footprint tables

CO2E_PER_T_BIOMASS = CARBON_FRACTION * CO2_PER_C   # 1.723 t CO2e per t dry biomass (all its carbon, as CO2)


def as_dict() -> dict:
    return {"carbon_fraction": CARBON_FRACTION, "co2_per_c": round(CO2_PER_C, 4), "root_shoot": ROOT_SHOOT,
            "combustion": COMBUSTION, "z90": Z90, "default_aet_mm": DEFAULT_AET_MM}
