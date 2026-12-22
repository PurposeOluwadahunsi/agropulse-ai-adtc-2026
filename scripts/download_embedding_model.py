"""
Download the embedding model AgroPulse AI needs, for later offline use.

Run once while online, before `python knowledge/ingest.py`:

    python scripts/download_embedding_model.py

core/embedder.py never downloads anything itself. It only reads the
Hugging Face cache layout that this script creates under models/.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ID   = "sentence-transformers/all-MiniLM-L6-v2"
CACHE_DIR = Path(__file__).resolve().parent.parent / "models"

# The PyTorch safetensors weights are enough; skip the other formats.
IGNORE = ["*.onnx", "onnx/*", "openvino/*", "*.h5", "*.ot", "*.msgpack", "pytorch_model.bin"]


def main() -> int:
    from huggingface_hub import snapshot_download

    print(f"Downloading {REPO_ID} to {CACHE_DIR} ...")
    try:
        path = snapshot_download(
            repo_id=REPO_ID, cache_dir=str(CACHE_DIR), ignore_patterns=IGNORE
        )
    except Exception as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        print("Check your internet connection and run this script again.", file=sys.stderr)
        return 1

    print(f"Done: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
