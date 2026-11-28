from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from talksign._base import BaseClient

BASE = "https://api.example.invalid"  # never a real Talksign host
KEY = "sk-live-test_000000000000"


@pytest.fixture(autouse=True)
def _no_env_and_fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TALKSIGN_API_KEY", raising=False)
    monkeypatch.delenv("TALKSIGN_BASE_URL", raising=False)
    monkeypatch.setattr(BaseClient, "_retry_delay", staticmethod(lambda attempt, response: 0.0))


def make_clip(path: Path, *, frames: int = 6, color: str | None = None, size: str = "64x48", rate: int = 30) -> bytes:
    src = f"color=c={color}:s={size}:r={rate}" if color else f"testsrc=size={size}:rate={rate}"
    subprocess.run(
        [
            "nice",
            "-n",
            "19",
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            src,
            "-frames:v",
            str(frames),
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-threads",
            "1",
            str(path),
        ],
        check=True,
    )
    return path.read_bytes()


@pytest.fixture(scope="session")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    d = tmp_path_factory.mktemp("clips")
    return {
        "red": make_clip(d / "red.mp4", color="red"),
        "blue": make_clip(d / "blue.mp4", color="blue"),
        "green": make_clip(d / "green.mp4", color="green"),
        "idle": make_clip(d / "idle.mp4", color="black", frames=4),
        "test": make_clip(d / "test.mp4", frames=10),
    }
