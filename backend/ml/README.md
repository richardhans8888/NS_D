# NusaCarbon CNN: U-Net for land cover and biomass, with a quantization study

## What it is

A multi-task U-Net (Ronneberger et al. 2015) that reads 14 bands per 10 m pixel and predicts two things at once:

| Input (14 channels) | Output |
|---|---|
| Sentinel-2 B2 B3 B4 B5 B6 B7 B8 B8A B11 B12, NDVI, NDWI | 9 Dynamic World land-cover classes (softmax) |
| Sentinel-1 VV, VH (radar, sees through cloud and smoke) | Above-ground biomass density, Mg/ha (softplus) |

- 3.33 M parameters, 21 convolution layers. Encoder 32 → 64 → 128 → 256, bottleneck, decoder with skip connections.
- Labels: Dynamic World V1 (Brown et al. 2022). Biomass targets: GEDI L4A v2.1 footprints, quality-filtered (Dubayah et al.).
- Training regions: Sumatra, Kalimantan, Java–Bali, Nusa Tenggara, Maluku. Validation: Sulawesi. **Test: Papua**, never seen in training. So the reported accuracy is spatial transfer, not a random pixel split.

## Run it (on the Mac, from the AI folder)

```bash
bash setup-ml.sh            # PyTorch 2.9.1 (Apple GPU / MPS when available)
bash train-cnn.sh           # data from Earth Engine → train 40 epochs → quantization study
bash run.sh                 # the app now runs the CNN after every detection and in every analysis
```

`bash train-cnn.sh 100 60` uses 100 patches per region and 60 epochs. `bash train-cnn.sh --skip-data` retrains on the patches you already have.

## Outputs for the paper (`backend/ml/models/`)

| File | What |
|---|---|
| `metrics.json` | Validation and test: overall accuracy, mean IoU, Cohen's κ, per-class precision / recall / F1 / IoU, confusion matrix, biomass RMSE / bias / R², training curve |
| `quantization.csv` / `.json` | One row per precision: file size, CPU latency (1 thread and all threads), OA, mIoU, κ, tree F1, biomass RMSE / R², Δ vs FP32, ΔCO₂e on 1,000 ha of predicted tree cover |
| `unet_fp32.pt`, `unet_int8_static.pt`, `unet_int8_qat.pt` | The weights the app loads (INT8 static by default; set `NC_CNN_VARIANT=fp32` to compare) |

### Precisions compared

1. **FP32**: the reference.
2. **FP16**: half precision on the Apple GPU (MPS). On a CPU without native FP16 convolution the accuracy effect is simulated and latency is not reported.
3. **INT8 dynamic**: PyTorch dynamic quantization only converts Linear layers, so a convolutional network is left almost unchanged. It is kept on purpose, to show why CNNs need static quantization.
4. **INT8 static (post-training)**: Conv-BN-ReLU fused, weights per-channel, activations calibrated on 32 training patches. Uses the qnnpack engine on Apple silicon and fbgemm on x86.
5. **INT8 QAT**: quantization-aware training. Fake-quant nodes are inserted and the network is fine-tuned for 3 epochs before conversion.

In a pipeline test on synthetic data, static INT8 was 3.9× smaller and 3.6× faster than FP32, for −0.004 mIoU. Your real numbers come from `train-cnn.sh`.

## Honest limits

- **Dynamic World labels.** The labels are themselves a model's output, so the land-cover accuracy is "agreement with Dynamic World". To measure against human labels, evaluate on the expert-annotated Dynamic World validation tiles (Zenodo record 4766508) that fall in Southeast Asia.
- **Biomass targets.** GEDI footprints are sparse (about 25 m circles), so the biomass head is trained on a few percent of pixels. Its error is higher than the land-cover head's.
- **Composite year.** The training composite year is 2023 (`config.YEAR_WINDOW`), because the public GEDI L4A archive ends in 2023.

## Individual trees

- **Satellite imagery (`app/trees.py`).** Sentinel-2 pixels are larger than a tree crown, so tree counting uses the Meta/WRI 1 m canopy height map (Tolan et al. 2024). The method:
  - local maxima in 1 ha plots;
  - diameter from height, by inverting Chave et al. (2014) eq. 6a;
  - biomass from Chave eq. 4.
- **Drone or aerial RGB at 10–50 cm (`ml/deepforest_count.py`).** Install with `bash setup-ml.sh --deepforest`, then run `python -m ml.deepforest_count ortho.tif`. DeepForest (Weinstein et al. 2020) is a RetinaNet CNN. It writes one box per crown to CSV and GeoJSON.
- **Detectree2 (Ball et al. 2023).** This is Mask R-CNN trained on Malaysian Borneo and is the stronger choice for Indonesian forest. It needs detectron2, which is easiest on Linux with an NVIDIA GPU.

## Cite

Ronneberger et al. 2015 (U-Net) · Brown et al. 2022 (Dynamic World) · Dubayah et al. (GEDI L4A) · Tolan et al. 2024 (canopy height) · Chave et al. 2014 (allometry) · Weinstein et al. 2020 (DeepForest) · Ball et al. 2023 (Detectree2) · Jacob et al. 2018, *Quantization and training of neural networks for efficient integer-arithmetic-only inference*, CVPR (INT8 quantization).
