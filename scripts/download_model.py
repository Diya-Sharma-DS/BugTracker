#!/usr/bin/env python3
"""Download all-MiniLM-L6-v2 (ONNX) at a pinned revision and verify its checksums."""

import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = (
    "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/"
    "751bff37182d3f1213fa05d7196b954e230abad9/"
)
FILES = {
    "model.onnx": (
        "onnx/model.onnx",
        "759c3cd2b7fe7e93933ad23c4c9181b7396442a2ed746ec7c1d46192c469c46e",
    ),
    "tokenizer.json": (
        "tokenizer.json",
        "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
    ),
}


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main(destination: str = "models/minilm") -> None:
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    for name, (remote, checksum) in FILES.items():
        path = target / name
        if path.is_file() and sha256(path) == checksum:
            print(f"{name}: already present")
            continue
        print(f"{name}: downloading")
        urllib.request.urlretrieve(BASE + remote, path)  # noqa: S310 - fixed https URL
        if sha256(path) != checksum:
            path.unlink()
            sys.exit(f"{name}: checksum mismatch, file removed")
    print(f"Model ready in {target}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
