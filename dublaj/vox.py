"""Explicit local-only voice profiles and prompt continuation."""

import hashlib
import os
from functools import lru_cache
from pathlib import Path

from . import providers, sound
from .script import Profile


def model_path():
    return Path(os.getenv("DUBLAJ_VOX", providers.models() / "vox")).expanduser().resolve()


def store(data, offset_ms=0, length_ms=10000):
    y = sound.decode(data)[offset_ms * sound.MS : (offset_ms + length_ms) * sound.MS]
    sound.bounds(y)
    audio = sound.encode(y)
    key = hashlib.sha256(audio).hexdigest()
    folder = providers.home() / "references"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (key + ".wav")
    if not path.exists():
        path.write_bytes(audio)
    return {"id": key, "ms": round(len(y) / (sound.SR // 1000))}


def options(project, cue):
    name = cue.voice or project.voice
    profile = project.profiles.get(name)
    if profile is None:
        if name != "default":
            raise ValueError("Ses profili bulunamadı")
        profile = Profile()

    def path(key):
        f = providers.home() / "references" / (key + ".wav")
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != key:
            raise ValueError("Referans WAV bulunamadı")
        return str(f)

    text = cue.text
    if project.tagged and cue.style:
        text = f"({cue.style})" + text
    kw = dict(text=text, cfg_value=cue.cfg, inference_timesteps=cue.steps)
    if profile.mode in ("voice", "both"):
        kw["reference_wav_path"] = path(profile.reference)
    if profile.mode in ("prompt", "both"):
        kw.update(prompt_wav_path=path(profile.prompt), prompt_text=profile.transcript)
    return kw


@lru_cache(maxsize=1)
def load():
    import torch
    from voxcpm import VoxCPM

    device = os.getenv("DUBLAJ_DEVICE", "auto")
    previous = torch.get_default_dtype()
    try:
        if (
            device in ("auto", "cuda")
            and torch.cuda.is_available()
            and torch.cuda.is_bf16_supported()
            and os.getenv("DUBLAJ_LOW_RAM", "1") == "1"
        ):
            torch.set_default_dtype(torch.bfloat16)
        return VoxCPM.from_pretrained(
            str(model_path()),
            load_denoiser=False,
            local_files_only=True,
            optimize=False,
            device=device,
        )
    finally:
        torch.set_default_dtype(previous)


def speak(project, cue):
    with providers.local_lock:
        model = load()
        y = model.generate(**options(project, cue))
        return sound.encode(y, model.tts_model.sample_rate)
