import os
import urllib.request
from pathlib import Path

url = "https://huggingface.co/alvdansen/flux_film_foto/resolve/main/araminta_k_flux_film_foto.safetensors"
models_root = Path(os.environ.get("DRAMA_MODELS_ROOT") or (Path(__file__).resolve().parent.parent / "models"))
dst = models_root / "loras" / "flux_film_foto.safetensors"
dst.parent.mkdir(parents=True, exist_ok=True)

print(f"Downloading {url} to {dst}...", flush=True)

def reporthook(blocknum, blocksize, totalsize):
    read = blocknum * blocksize
    if totalsize > 0:
        pct = min(100.0, read * 100.0 / totalsize)
        if blocknum % 500 == 0:
            print(f"  Downloaded: {read/1024/1024:.1f} MB / {totalsize/1024/1024:.1f} MB ({pct:.1f}%)", flush=True)

urllib.request.urlretrieve(url, dst, reporthook=reporthook)
print(f"Downloaded successfully: {dst} ({dst.stat().st_size / 1024 / 1024:.1f} MB)")
