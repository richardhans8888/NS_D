"""Two hand-made tables from the literature search (Oct 2026), written into grouping_data.sqlite and data/05_references/.

methods_and_references   how forest damage and carbon loss have been measured before: by hand in the field, by people
                         looking at pictures, by satellite products, by models. Each row: what it measures, which carbon
                         group it serves, how this study uses it, and the link.
recorded_benchmarks      what other people recorded about our events (counts, areas, deaths, durations, carbon), so the
                         notebook can set our numbers next to theirs. 'checked' = read on the linked page for this study;
                         'from memory' = still to verify before citing.
"""
import sqlite3
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1]
DB = DATA / "grouping_data.sqlite"
OUT = DATA / "05_references"

M = [
    # era, kind, method, measures, groups, how_we_use_it, reference, url, checked
    (1968, "Manual (field)", "Line-intersect sampling of dead wood",
     "Volume of fallen dead wood along measured transects", "Break, Burn",
     "The textbook way to measure the dead-wood pool that our four-pool model says will rot into the air",
     "Van Wagner 1968 (method); as used in Lutes et al., FIREMON Fuel Load protocol, USDA RMRS-GTR-164", "https://www.nrfirescience.org/sites/default/files/2023-08/rmrs_2002_lutes_d001.pdf", "partly"),
    (1989, "Manual (field)", "Indonesia National Forest Inventory (NFI) plots",
     "Every tree's diameter (DBH > 20 cm) and height in 1-ha permanent plots on a 20 x 20 km grid; carbon via Chave allometry",
     "All (carbon before the disaster)", "Ground truth for how much carbon a forest held; the satellite biomass map stands in for it here",
     "Harja, Dewi, Heryawan & van Noordwijk 2011, ALLREDDI Brief 02 (ICRAF)", "https://cifor-icraf.org/publications/sea/Publications/files/policybrief/PB0019-11.pdf", "checked"),
    (2002, "Satellite + field", "Peat-fire carbon from burned area x peat depth",
     "Burned area from satellite images combined with field-measured peat burn depth", "Burn",
     "The classic Indonesian fire-carbon estimate (1997 fires: 0.81-2.57 Gt C); recorded benchmark for Burn",
     "Page et al. 2002, Nature 420:61-65", "https://ideas.repec.org/a/nat/nature/v420y2002i6911d10.1038_nature01131.html", "checked"),
    (2006, "Manual (field)", "Composite Burn Index (CBI)",
     "Burn severity scored by eye in field plots (soil, understory, canopy strata), used to calibrate the satellite dNBR",
     "Burn", "Tells what a dNBR value means on the ground; our 'burn' signal is dNBR",
     "Key & Benson 2006, FIREMON Landscape Assessment, USDA RMRS-GTR-164-CD: LA 1-51", "https://pubs.usgs.gov/publication/2002085", "checked"),
    (2006, "Satellite", "dNBR burn severity (Normalized Burn Ratio before minus after)",
     "Change in NIR vs SWIR2 reflectance between before and after images", "Burn",
     "Feature d_nbr in our data (after minus before; dNBR = -d_nbr)",
     "Key & Benson 2006 (same report)", "https://www.frames.gov/catalog/598", "checked"),
    (2007, "Satellite + field", "Field plots + Landsat for storm-killed trees",
     "Trees killed or damaged by Hurricane Katrina: ~320 million large trees, ~105 Tg C", "Break",
     "Proof that plot counts plus satellite change can scale storm mortality to carbon; recorded benchmark for Break",
     "Chambers et al. 2007, Science 318:1107", "https://www.loe.org/images/content/080104/Chamberscience.pdf", "checked"),
    (2013, "Satellite", "Hansen Global Forest Change (annual loss, 30 m)",
     "Year each 30 m pixel lost its tree cover, 2001-2024", "All",
     "The 'what actually happened' label our detectors are scored against",
     "Hansen et al. 2013, Science 342:850-853", "https://pubs.usgs.gov/publication/70048671", "checked"),
    (2016, "Manual (visual interpretation)", "Collect Earth (FAO Open Foris)",
     "People label sample plots by looking at very-high-resolution images in Google Earth plus NDVI time series; ~46 plots per person per day",
     "All", "How to build a hand-checked validation set for our detector (e.g. 200 points per group)",
     "Bey et al. 2016, Remote Sensing 8(10):807", "https://www.mdpi.com/2072-4292/8/10/807", "checked"),
    (2016, "Satellite", "GLAD forest disturbance alerts (Landsat, weekly)",
     "Weekly loss alerts for humid tropical forest; tested in Kalimantan", "All",
     "An existing operational detector to compare ours with",
     "Hansen et al. 2016, Environmental Research Letters (Humid tropical forest disturbance alerts using Landsat data)", "https://doaj.org/article/38cac5c5db5c499a90e5906032b5aa8c", "checked"),
    (2017, "Satellite + model", "GFED4s fire emissions",
     "Burned area and fire carbon emissions at 0.25 deg, 1997-2016 (~2.2 Pg C per year globally)", "Burn",
     "Recorded fire emissions to set beside our Burn-group carbon",
     "van der Werf et al. 2017, Earth Syst. Sci. Data 9:697-720", "https://essd.copernicus.org/articles/9/697/2017/", "checked"),
    (2019, "Manual (visual interpretation) + field", "Landslide mapping after the Palu earthquake",
     "Landslides and lateral spreads mapped from images and field visits; linked to irrigated rice fields", "Break",
     "Recorded landslide evidence for B10",
     "Bradley et al. 2019, Nature Geoscience (Earthquake-triggered 2018 Palu Valley landslides enabled by wet rice cultivation)",
     "https://earthobservatory.sg/research/publications/earthquake-triggered-2018-palu-valley-landslides-enabled-by-wet-rice-cultivation", "checked"),
    (2020, "Method", "Spatial cross-validation of mapping models",
     "Random CV R2 0.53 fell to 0.14 under spatial CV for a biomass map", "All",
     "Why every score in our notebooks is spatially blocked",
     "Ploton et al. 2020, Nature Communications 11:4540", "https://www.nature.com/articles/s41467-020-18321-y", "checked"),
    (2021, "Satellite", "RADD radar forest-disturbance alerts (Sentinel-1, 10 m)",
     "Disturbances >= 0.2 ha detected through cloud every 6-12 days", "Break, Hidden",
     "Radar is what separates real loss from 'Hidden' (ash, haze, cloud); our features vv / vh",
     "Reiche et al. 2021, Environmental Research Letters 16:024005", "https://doaj.org/article/322b5b1914b64f76b45d07c5c91f3c56", "checked"),
    (2021, "Satellite (radar)", "Damage Proxy Map, Semeru eruption (Sentinel-1, ARIA)",
     "Radar change between Aug-Nov 2021 and 7 Dec 2021 showing pyroclastic-flow and lahar damage (30 m)", "Burn, Hidden",
     "Recorded damage map for B01 to compare with our detector",
     "Earth Observatory of Singapore Remote Sensing Lab (EOS-RS), Sentinel Asia", "https://sentinel-asia.org/EO/2021/article20211204ID/EOS/EOS-RS_202112_DPM_S1_Indonesia_Semeru_Volcano_v0.8_TXT.txt", "checked"),
    (2021, "Satellite", "ESA CCI above-ground biomass maps",
     "Biomass (Mg/ha) at ~100 m; global forest 522 Pg in 2010", "All", "Carbon before the event in every cell",
     "Santoro et al. 2021, Earth Syst. Sci. Data 13:3927-3950", "https://doi.org/10.5194/essd-13-3927-2021", "checked"),
    (2023, "Field + satellite", "Windthrow tree mortality: field inventory vs Landsat / Sentinel-2 / WorldView-2",
     "Field mortality 26.9 +/- 11.1 %; all three satellites gave similar estimates (26.5-30.3 %)", "Break",
     "Shows a satellite can count storm-killed trees about as well as a field crew; benchmark for B12",
     "Emmert et al. 2023, Remote Sensing 15(16):4027", "https://doaj.org/article/088bf8d30cdf40a69bf193bec07e8f3e", "checked"),
    (2023, "Manual (visual interpretation)", "Palu landslide inventory for susceptibility modelling",
     "1,273 earthquake-induced landslides mapped and split into training / test series", "Break",
     "Recorded landslide count for B10",
     "Arifianti et al. 2023, Rudarsko-geolosko-naftni zbornik 38(3):43-54", "https://hrcak.srce.hr/en/307307", "checked"),
    (2024, "Satellite (visual)", "Before / after Landsat images of the Ruang eruption",
     "12 Apr 2024 green island; 20 Apr 2024 blanketed by tephra", "Hidden, Burn",
     "Recorded evidence for G13",
     "NASA Earth Observatory, 'A blanket of ash from Ruang' (24 Apr 2024)", "https://science.nasa.gov/earth/earth-observatory/a-blanket-of-ash-from-ruang-152716/", "checked"),
]

R = [
    # case_id, quantity, value, unit, note, source, url, checked
    ("B10", "earthquake-induced landslides mapped", 1273, "landslides", "inventory used for susceptibility modelling",
     "Arifianti et al. 2023", "https://hrcak.srce.hr/en/307307", "checked"),
    ("B12", "deaths in NTT from Cyclone Seroja (as of 6 Apr 2021)", 84, "people", "16 of them in Lembata; 103 missing",
     "BNPB via Databoks", "https://databoks.katadata.co.id/en/environment/statistics/587825aba7ac1f7/the-death-toll-from-tropical-cyclone-seroja-in-ntt-reaches-84-people", "checked"),
    ("B12", "deaths in Lembata", 16, "people", "", "BNPB via Databoks",
     "https://databoks.katadata.co.id/en/environment/statistics/587825aba7ac1f7/the-death-toll-from-tropical-cyclone-seroja-in-ntt-reaches-84-people", "checked"),
    ("B01", "radar damage map of pyroclastic flows and lahars", None, "map", "Sentinel-1, 7 Dec 2021 vs Aug-Nov 2021, 30 m",
     "EOS-RS / Sentinel Asia", "https://sentinel-asia.org/EO/2021/article20211204ID/EOS/EOS-RS_202112_DPM_S1_Indonesia_Semeru_Volcano_v0.8_TXT.txt", "checked"),
    ("G13", "eruption start", None, "date 2024-04-16", "Landsat 12 Apr (before) and 20 Apr (after) 2024",
     "NASA Earth Observatory", "https://science.nasa.gov/earth/earth-observatory/a-blanket-of-ash-from-ruang-152716/", "checked"),
    ("G15", "duration of flooding in Sintang", 30, "days (about one month)", "late Oct to ~21 Nov 2021",
     "Antara News", "https://en.antaranews.com/news/201073/understanding-sintang-flood-through-spatial-analysis", "checked"),
    ("G15", "accumulated rainfall", 294, "mm", "", "Antara News", "https://en.antaranews.com/news/201073/understanding-sintang-flood-through-spatial-analysis", "checked"),
    ("G15", "river discharge vs capacity", 15877, "m3/s (capacity 12,280)", "", "Antara News",
     "https://en.antaranews.com/news/201073/understanding-sintang-flood-through-spatial-analysis", "checked"),
    ("NATIONAL", "carbon released by the 1997 Indonesian peat and forest fires", 1.69, "Gt C (range 0.81-2.57)", "mid-point of the range",
     "Page et al. 2002", "https://ideas.repec.org/a/nat/nature/v420y2002i6911d10.1038_nature01131.html", "checked"),
    ("EXTERNAL", "carbon in trees killed by Hurricane Katrina", 105, "Tg C (range 92-112)", "Break-group reference outside Indonesia",
     "Chambers et al. 2007", "https://www.loe.org/images/content/080104/Chamberscience.pdf", "checked"),
    ("EXTERNAL", "field-measured windthrow tree mortality, Central Amazon", 26.9, "% (+/- 11.1)", "single 2015 storm",
     "Emmert et al. 2023", "https://doaj.org/article/088bf8d30cdf40a69bf193bec07e8f3e", "checked"),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    m = pd.DataFrame(M, columns=["year", "kind", "method", "what_it_measures", "carbon_groups", "how_we_use_it", "reference", "url", "checked"])
    r = pd.DataFrame(R, columns=["case_id", "quantity", "value", "unit", "note", "source", "url", "checked"])
    con = sqlite3.connect(DB)
    m.to_sql("methods_and_references", con, if_exists="replace", index=False)
    r.to_sql("recorded_benchmarks", con, if_exists="replace", index=False)
    con.commit()
    m.to_csv(OUT / "methods_and_references.csv", index=False)
    r.to_csv(OUT / "recorded_benchmarks.csv", index=False)
    print(len(m), "methods,", len(r), "recorded numbers")


if __name__ == "__main__":
    main()
