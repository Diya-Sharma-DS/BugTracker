#!/usr/bin/env python3
"""Fetch the public bug reports used by the evaluation (logpai/bugrepo). Not redistributed."""

import io
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://raw.githubusercontent.com/logpai/bugrepo/master/"
TARGET = Path("data/eval")


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    print("Eclipse Platform ...")
    with urllib.request.urlopen(BASE + "EclipsePlatform/eclipse_platform.zip") as response:  # noqa: S310
        zipfile.ZipFile(io.BytesIO(response.read())).extract("eclipse_platform.csv", TARGET)
    print("Thunderbird ...")
    urllib.request.urlretrieve(  # noqa: S310
        BASE + "Thunderbird/mozilla_thunderbird.csv", TARGET / "mozilla_thunderbird.csv"
    )
    print(f"Done: {TARGET}")


if __name__ == "__main__":
    main()
