"""Downloads the matching model (about 210 MB, Apache 2.0). Run once: python -m dhoondo.get_model"""

import hashlib
import sys
from pathlib import Path

import httpx

from dhoondo.settings import get_settings

# A fixed version with known fingerprints, so the model can't change underneath us.
SOURCE = (
    "https://huggingface.co/Marqo/marqo-fashionSigLIP/resolve/"
    "c56244cc94f92419e8369fa71efdaf403b124ce8/"
)
FILES = {
    "onnx/vision_model_int8.onnx": (
        "dae6e934667af50590c3d0ca69c7b14edc71f4df1b4f670e5ba6bc623495b691"
    ),
    "onnx/text_model_int8.onnx": (
        "f5a7995e029c6ee9346fa46857661c4a171d28b164fa7703b85a527d73adf170"
    ),
    "tokenizer.json": "5bc9b16db0e7adf5c9a2bd57f8f9c8e6ebdaabe75679cc956d007f78036d5b4a",
}


def fingerprint(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = folder / Path(name).name
        if target.exists() and fingerprint(target) == expected:
            print(f"{target.name}: already here")
            continue
        partial = target.with_suffix(".part")
        with (
            httpx.stream("GET", SOURCE + name, follow_redirects=True, timeout=60) as response,
            partial.open("wb") as file,
        ):
            response.raise_for_status()
            for chunk in response.iter_bytes(1 << 20):
                file.write(chunk)
        if fingerprint(partial) != expected:
            partial.unlink()
            raise SystemExit(f"{target.name}: the download is damaged or was changed")
        partial.replace(target)
        print(f"{target.name}: downloaded")


if __name__ == "__main__":
    sys.exit(fetch(get_settings().model_dir))
