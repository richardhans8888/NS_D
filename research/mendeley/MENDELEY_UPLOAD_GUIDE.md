# Uploading the NusaCarbon dataset to Mendeley Data

Everything is in `Semester 5/AI/research/mendeley/` on your Mac. Nothing private (GitHub repo, keys, database) is in it, only the public dataset:

| File | What it is |
|---|---|
| `Indonesia_disaster_forest_cells_v1.zip` | The dataset (55 files, 70 MB): cells, footprints, predictions, results, supplements S1–S6, code, licence |
| `README.md` | The same README that is inside the zip. Upload it separately too, so it can be read on the dataset page |
| `data_dictionary.csv` | Every column explained. Upload it separately too |
| `Dataset_Description_NusaCarbon.pdf` | 3-page description: what is inside, the 16 sites, every folder and column, and the links to all public sources. Upload it so readers and your lecturer can see the contents without unzipping |

## Step by step

1. Go to **data.mendeley.com**, log in with your own Mendeley/Elsevier account, and click **New dataset** (or "My data" → "New dataset").
2. **Reserve the DOI first.** The draft page shows the DOI the dataset will get, something like `10.17632/abcd1234ef.1`. **Copy it and send it to Claude**, who will put it into reference #22, the paper PDF and Overleaf zip, and the e-PDP Open Data form.
3. Upload the four files above.
4. Fill in the fields with the values below.
5. Click **Publish**. Mendeley may take a short moderation check before the dataset goes public. After publishing, changes need a new version, so check everything first.

## Field values (copy and paste)

**Title:**
Bitemporal Sentinel-1/2, forest-loss and forest-carbon cells for 16 disaster and clearing sites in Indonesia

**Description:**

> One row per 500 m forest cell inside an 80 × 80 km box around each of 16 Indonesian sites: 11 natural disasters (peat fires, a pyroclastic flow, eruptions, a tsunami, landslides, a cyclone, floods) and five human-clearing reference sites, 268,217 cells in total. Each cell has Sentinel-2 optical indices and Sentinel-1 radar backscatter before and after the event, the Hansen Global Forest Change loss label of the event years, terrain, ESA CCI above-ground biomass, and the carbon stock and carbon lost.
>
> Also included: independent event footprints (MODIS burned area, a Sentinel-1 flood signal, hazard-zone rules), out-of-fold and leave-one-site-out model predictions, attribution and benchmark results, supplementary tables S1–S6, Hansen loss time series 2001–2024, daily weather, hazard records, a data dictionary, and a notebook that reproduces every number of the related article (204 checks).
>
> All inputs are public: ESA / EU Copernicus (Sentinel-1/2, Copernicus DEM, CCI Biomass), University of Maryland and Google (Hansen GFC v1.12), NASA (MODIS MCD64A1, POWER), ECMWF (ERA5), NOAA NCEI and USGS. See README.md for the folders, definitions and source terms.

**Steps to reproduce:**

> Unzip the archive. Join any files on case_id, row, col. To reproduce the article, open code/reproduce_paper_results.ipynb, run pip install -r code/requirements.txt, and Run All. With RETRAIN = False it uses the saved predictions (a few minutes); with RETRAIN = True it retrains every model (10–25 minutes). Sentinel data were processed from Sentinel-2 L2A (Element84 Earth Search) and Sentinel-1 RTC (Microsoft Planetary Computer); the acquisition scripts are in code/.

**Contributors / authors** (in this order; affiliation for each: *Bina Nusantara University*):
1. Richard Hans
2. Evelyn Jane Sutjiadi
3. Riki Awal Syahputra
4. Kenny Tang
5. Yenny Chen
6. Jude Joseph Lamug Martinez

**Institution:** Bina Nusantara University

**Categories / keywords** (pick from the list where possible, otherwise type them in):
Remote Sensing · Forestry · Carbon Sequestration · Natural Disaster · Machine Learning · Earth Observation · Indonesia

**Licence:** CC BY 4.0

**Version:** 1

**Related links** (optional):
- Hansen Global Forest Change: https://doi.org/10.1126/science.1244693 (relation: "is derived from" or "references")
- Later, when the paper or the Data in Brief article has a DOI, add it as the related article

## After publishing

- The public link is `https://doi.org/` followed by the DOI from step 2.
- Send the DOI to Claude to finish reference #22 and rebuild the final PDF, the Overleaf zip and the e-PDP Open Data form.
- Reply to Ms Yenny with the link.
