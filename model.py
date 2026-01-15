import os
import torch
import whisper

# Work around oneDNN/mkldnn issues on some CPUs.
torch.backends.mkldnn.enabled = False
torch.set_num_threads(int(os.getenv("OMP_NUM_THREADS", "1")))
torch.set_num_interop_threads(1)

# Load once at import time so FastAPI can reuse it between requests.
# Use a larger default model for better accuracy; allow override via env var.
MODEL_NAME = os.getenv("WHISPER_MODEL", "small")
model = whisper.load_model(MODEL_NAME)
