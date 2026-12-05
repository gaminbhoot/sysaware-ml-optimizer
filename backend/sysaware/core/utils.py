import hashlib
import os
from pathlib import Path


def _hash_file(path: Path, chunk_size: int) -> bytes:
    digest = hashlib.sha256()
    with path.open("rb") as checkpoint:
        for block in iter(lambda: checkpoint.read(chunk_size), b""):
            digest.update(block)
    return digest.digest()


def calculate_model_hash(model_path: str, chunk_size: int = 1024 * 1024) -> str:
    """Fingerprint a checkpoint file or a directory of model files."""
    if not model_path:
        return "unknown"
    model = Path(model_path)
    try:
        if model.is_file():
            return _hash_file(model, chunk_size).hex()
        if not model.is_dir():
            return "unknown"

        files = sorted(path for path in model.rglob("*") if path.is_file())
        if not files:
            return "unknown"
        digest = hashlib.sha256(b"sysaware:model-directory:v1\0")
        for path in files:
            digest.update(os.fsencode(path.relative_to(model).as_posix()) + b"\0")
            digest.update(_hash_file(path, chunk_size))
        return digest.hexdigest()
    except OSError:
        return "error_calculating_hash"
