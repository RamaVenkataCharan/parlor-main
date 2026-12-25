"""Offline model selection. Only the explicit setup command can download weights."""
from __future__ import annotations

from collections.abc import Mapping
import argparse
import hashlib
import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
PREFERENCE = ".parlor-engine"
REPO = "google/gemma-4-E4B-it-qat-q4_0-gguf"
REVISION = "e998672c8018dd704e347d3b6843c112547244d1"
QUALITY = {
    "gemma-4-E4B_q4_0-it.gguf": "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee",
    "gemma-4-E4B-it-mmproj.gguf": "7498a37cb619e55f2fcf87eb931f56e99389ed6d432e4c5c66110694c0d65578",
}
PAIRS = {
    "quality": tuple(QUALITY),
    "fast": ("gemma-4-E2B_q4_0-it.gguf", "gemma-4-E2B-it-mmproj.gguf"),
}


def profile(directory: Path, env: Mapping[str, str]) -> str:
    """External servers own their weights. Explicit per-process overrides win."""
    if env.get("LLAMA_SERVER_URL"):
        return "external"
    value = env.get("PARLOR_ENGINE", "").strip().lower()
    pref = directory / PREFERENCE
    if not value and pref.is_file():
        value = pref.read_text(encoding="utf-8").strip()
    if value and value not in ("configured", *PAIRS):
        raise ValueError("Choose fast, quality or configured for PARLOR_ENGINE.")
    return value or "configured"


def files(directory: Path, choice: str) -> tuple[str, str]:
    """Resolve both halves of one pair, never a mix of .env and profile paths."""
    weights, projector = (directory / name for name in PAIRS[choice])
    for path in (weights, projector):
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path.name}. Run the Parlor engine setup again.")
        with path.open("rb") as fp:
            if fp.read(4) != b"GGUF":
                raise ValueError(f"{path.name} does not have a GGUF header")
    return str(weights), str(projector)


def runtime_flags(choice: str) -> list[str]:
    if choice == "quality":
        # Leave the GPU layer count unset so llama.cpp can split layers onto
        # host memory. Reserve headroom for the compositor, face mesh and TTS.
        return ["--offline", "--fit", "on", "--fit-target", "640", "-fa", "auto"]
    if choice == "fast":
        return ["--offline", "-ngl", "99", "-fa", "auto"]
    return ["-ngl", "99"]


def _verify(path: Path, expected: str) -> None:
    with path.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch for {path.name}. No model change was made.")


def _fetch(destination: Path, expected: str) -> None:
    """Commit the download only after matching Google's SHA-256."""
    from urllib.request import urlopen

    url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{destination.name}"
    print(f"Downloading {destination.name} from Google's public model repository...", flush=True)
    with NamedTemporaryFile(dir=destination.parent, suffix=".partial", delete=False) as fp:
        temp = Path(fp.name)
    try:
        with urlopen(url, timeout=120) as response, temp.open("wb") as sink:
            if not response.geturl().startswith("https://"):
                raise ValueError("Expected HTTPS")
            shutil.copyfileobj(response, sink, 1024 * 1024)
        _verify(temp, expected)
        if destination.exists():
            _verify(destination, expected)
        else:
            temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


def select(directory: Path, choice: str, download: bool = False) -> None:
    if choice not in (*PAIRS, "configured"):
        raise ValueError("Unknown model profile")
    directory.mkdir(parents=True, exist_ok=True)
    if choice == "quality":
        for name, expected in QUALITY.items():
            path = directory / name
            if path.is_file():
                _verify(path, expected)
            elif download:
                _fetch(path, expected)
            else:
                raise FileNotFoundError(f"{name} is missing. Use quality --download to install.")
    if choice in PAIRS:
        files(directory, choice)
    with NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", delete=False) as fp:
        fp.write(choice + "\n")
        tmp = Path(fp.name)
    try:
        tmp.replace(directory / PREFERENCE)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Choose a local Parlor engine for the next start.")
    parser.add_argument("profile", choices=["fast", "quality", "configured"])
    parser.add_argument("--download", action="store_true", help="Fetch missing E4B weights (6.15 GB total)")
    args = parser.parse_args()
    if args.download and args.profile != "quality":
        parser.error("--download only applies to quality")
    try:
        select(MODEL_DIR, args.profile, args.download)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Setup failed. The previous selection was kept. {error}\n")
    print(f"Selected {args.profile}. Restart Parlor after ending the current session.")
    print("LLAMA_SERVER_URL and PARLOR_ENGINE, if set, override this preference.")
