# Uploading the NusaCarbon dataset to Zenodo

Everything you need is in this folder (`research/zenodo/` on your Mac):

| File | What it is |
|---|---|
| `Indonesia_disaster_forest_cells_v1.zip` | The dataset (55 files, 70 MB): cells, footprints, predictions, results, supplements S1–S6, code, licence |
| `README.md` | The same README that is inside the zip. Upload it separately too, so people can read it on the Zenodo page |
| `data_dictionary.csv` | Every column explained. Upload it separately too, so it previews on Zenodo |

## Step by step

1. Log in at **zenodo.org** with your own account (ORCID, GitHub or email), then click **New upload**.
2. **Files:** drag in the three files above.
3. **Digital Object Identifier:** for "Do you already have a DOI for this upload?", answer **No**, then click **Get a DOI now!**. Zenodo reserves a DOI like `10.5281/zenodo.1234567`. **Copy it and send it to Claude**, who will put it into reference #22, the paper PDF/zip and the e-PDP forms.
4. Fill in the form with the values below.
5. Click **Publish**. After publishing, the files cannot be changed (only a new version can be added), so check everything first.

## Form values (copy and paste)

**Resource type:** Dataset

**Title:**
Bitemporal Sentinel-1/2, forest-loss and forest-carbon cells for 16 disaster and clearing sites in Indonesia

**Publication date:** today's date

**Creators** (in this order; each with affiliation *Bina Nusantara University*; add an ORCID if the person has one):
1. Hans, Richard
2. Sutjiadi, Evelyn Jane
3. Syahputra, Riki Awal
4. Tang, Kenny
5. Chen, Yenny
6. Lamug Martinez, Jude Joseph

**Description:**

> One row per 500 m forest cell inside an 80 × 80 km box around each of 16 Indonesian sites: 11 natural disasters (peat fires, a pyroclastic flow, eruptions, a tsunami, landslides, a cyclone, floods) and five human-clearing reference sites, 268,217 cells in total. Each cell has Sentinel-2 optical indices and Sentinel-1 radar backscatter before and after the event, the Hansen Global Forest Change loss label of the event years, terrain, ESA CCI above-ground biomass, and the carbon stock and carbon lost.
>
> Also included: independent event footprints (MODIS burned area, a Sentinel-1 flood signal, hazard-zone rules), out-of-fold and leave-one-site-out model predictions, attribution and benchmark results, supplementary tables S1–S6, Hansen loss time series 2001–2024, daily weather, hazard records, a data dictionary, and a notebook that reproduces every number of the related article (204 checks).
>
> All inputs are public: ESA / EU Copernicus (Sentinel-1/2, Copernicus DEM, CCI Biomass), University of Maryland and Google (Hansen GFC v1.12), NASA (MODIS MCD64A1, POWER), ECMWF (ERA5), NOAA NCEI and USGS. See README.md for the folders, definitions and source terms.
>
> Related article: R. Hans et al., "Mechanism-Stratified Detection and Quantification of Disaster-Induced Forest Carbon Loss in Indonesia Using Bitemporal Sentinel-1 SAR and Sentinel-2 Multispectral Observations", 2026.

**Licenses:** Creative Commons Attribution 4.0 International (CC BY 4.0)

**Keywords** (add each one separately):
forest carbon · natural disturbance · Sentinel-1 · Sentinel-2 · forest loss · Indonesia · remote sensing · machine learning · disaster · peat fire

**Version:** 1.0

**Language:** English

**Publisher:** Zenodo (default)

**Related works** (optional but good; relation → identifier, scheme DOI, resource type):
- *Is derived from* → `10.1126/science.1244693` (Hansen et al. 2013, Global Forest Change), Journal article
- Later, when the paper or the Data in Brief article has a DOI: *Is supplement to* → that DOI

**Funding:** leave empty (no external funding)

**Visibility:** Public, with the files open to everyone. BINUS RTT asks for public access, so do **not** choose restricted or embargoed.

## After publishing

- Your public link is `https://doi.org/` followed by the DOI from step 3.
- Send the DOI to Claude to finish reference #22, the camera-ready PDF, the Overleaf zip and the e-PDP Open Data form.
- Reply to Ms Yenny / RTT with the link.
