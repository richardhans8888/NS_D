"""NusaCarbon convolutional models.

unet.py      multi-task U-Net (land cover + biomass) on Sentinel-2 + Sentinel-1 patches
data.py      builds the training set from Earth Engine (Sentinel-2/1 inputs, Dynamic World labels, GEDI L4A targets)
train.py     trains the U-Net and reports accuracy against held-out regions
quantize.py  FP32 vs FP16 vs INT8 (dynamic, static PTQ, QAT) comparison for the quantization study
infer.py     runs the trained model on a project area (used by the app)
deepforest_count.py  individual tree crowns on drone / aerial RGB with DeepForest (RetinaNet CNN)
"""
