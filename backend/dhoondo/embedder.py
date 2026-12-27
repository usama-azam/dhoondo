"""Turns images and text into vectors with Marqo-FashionSigLIP, running on ONNX Runtime.

Both encoders write into the same 768-number space, so a photo and a sentence that describe the
same product land close together. That is what lets one index serve photo search, text search and
"like this photo, but brown".
"""

from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image
from tokenizers import Tokenizer

IMAGE_SIZE = 224
DIMENSIONS = 768


def _session(path: Path, threads: int) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    # The arena keeps freed memory for reuse, which is too much for a 512 MB server.
    options.enable_cpu_mem_arena = False
    options.log_severity_level = 3
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def normalize(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


def preprocess(image: Image.Image) -> np.ndarray:
    """Same steps the model was trained with: squash to a square, scale to [-1, 1]."""
    resized = image.convert("RGB").resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BICUBIC)
    pixels = np.asarray(resized, dtype=np.float32) / 127.5 - 1.0
    return pixels.transpose(2, 0, 1)


class Embedder:
    def __init__(
        self,
        model_dir: Path,
        vision_file: str = "vision_model_int8.onnx",
        text_file: str = "text_model_int8.onnx",
        threads: int = 4,
    ) -> None:
        self._vision = _session(model_dir / vision_file, threads)
        self._text = _session(model_dir / text_file, threads)
        # The model's tokenizer.json already pads and cuts every text to 64 tokens.
        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json")).compile()

    def images(self, images: list[Image.Image]) -> np.ndarray:
        batch = np.stack([preprocess(image) for image in images])
        name = self._vision.get_inputs()[0].name
        return normalize(self._vision.run(["image_embeds"], {name: batch})[0])

    def texts(self, texts: list[str]) -> np.ndarray:
        encoded = self._tokenizer.encode_batch([text.lower().strip() for text in texts])
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        name = self._text.get_inputs()[0].name
        return normalize(self._text.run(["text_embeds"], {name: ids})[0])
