"""Recordings stay local. RVC runs through an operator-configured Applio checkout."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from pydantic import Field

from . import providers, sound
from .script import Record


class Convert(Record):
    take: str = Field(pattern="^[a-f0-9]{64}$")
    model: str = Field(min_length=1, max_length=128)
    pitch: int = Field(default=0, ge=-24, le=24)
    index_rate: float = Field(default=0.3, ge=0, le=1)


def catalog():
    base = os.getenv("DUBLAJ_APPLIO")
    if not base or not (Path(base) / "core.py").is_file():
        return {}
    root = Path(os.environ.get("DUBLAJ_RVC_MODELS", providers.models() / "rvc"))
    return {p.stem: p.resolve() for p in sorted(root.glob("*.pth")) if p.is_file()}


def read(key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid take")
    data = (providers.home() / "takes" / (key + ".wav")).read_bytes()
    if hashlib.sha256(data).hexdigest() != key:
        raise ValueError("Damaged recording")
    return data


def save(data, check=True):
    y = sound.decode(data)
    if check:
        sound.bounds(y)
    key = hashlib.sha256(data).hexdigest()
    directory = providers.home() / "takes"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / (key + ".wav")
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, target)
    return dict(id=key, ms=round(len(y) / (sound.SR // 1000)))


def import_audio(path):
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-nostdin",
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(path.resolve()),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "48000",
        "-t",
        "301",
        "-f",
        "s16le",
        "pipe:1",
    ]
    raw = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, timeout=120).stdout
    return save(sound.encode(np.frombuffer(raw, "<i2").astype("f") / 32768))


def convert(request):
    model = catalog()[request.model]
    index = model.with_suffix(".index")
    base = Path(os.environ["DUBLAJ_APPLIO"]).resolve()
    python = os.getenv("DUBLAJ_RVC_PYTHON", sys.executable)
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "original.wav"
        source.write_bytes(read(request.take))
        out = Path(folder) / "converted.wav"
        cmd = [
            python,
            str(base / "core.py"),
            "infer",
            "--input-path",
            str(source),
            "--output-path",
            str(out),
            "--pth-path",
            str(model),
            "--index-path",
            str(index) if index.is_file() else "",
            "--index-rate",
            str(request.index_rate if index.is_file() else 0),
            "--pitch",
            str(request.pitch),
            "--export-format",
            "WAV",
        ]
        env = {key: value for key, value in os.environ.items() if not key.startswith("DUBLAJ_")}
        from .runtime import gpu

        with gpu():
            subprocess.run(
                cmd,
                cwd=base,
                check=True,
                env=env,
                timeout=900,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return import_audio(out)
