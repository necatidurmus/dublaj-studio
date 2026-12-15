"""Import a scene once. Keep immutable dialogue, music and effects for later revisions."""

import io
import os
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from . import providers, runtime, sound, takes
from .exchange import read_script, table
from .script import Project, SceneMix, SceneTrack

SR, MS = sound.SR, sound.MS


LAYOUTS = {
    1: "M",
    2: "L R",
    3: "L R C",
    4: "L R BL BR",
    5: "L R C SL SR",
    6: "L R C LFE SL SR",
    7: "L R C LFE BC SL SR",
    8: "L R C LFE BL BR SL SR",
}
BITS = {0: "L", 1: "R", 2: "C", 3: "LFE", 4: "BL", 5: "BR", 8: "BC", 9: "SL", 10: "SR"}
PAN = {
    "M": (1.0, 1.0),
    "L": (1.0, 0.0),
    "R": (0.0, 1.0),
    "C": (0.7071, 0.7071),
    "LFE": (0.25, 0.25),
    "BL": (0.5, 0.0),
    "BR": (0.0, 0.5),
    "SL": (0.5, 0.0),
    "SR": (0.0, 0.5),
    "BC": (0.35, 0.35),
}


def layout(ch, mask, manual):
    if manual:
        labels = manual.upper().replace(",", " ").split()
        if len(labels) != ch or len(set(labels)) != ch or set(labels) - PAN.keys():
            raise ValueError("Kanal sırası ve ses dosyası uyuşmuyor")
        return labels, "manual"
    if mask and ch > 1:
        labels = [v for bit, v in BITS.items() if mask & (1 << bit)]
        if len(labels) == ch and mask.bit_count() == ch:
            return labels, "metadata"
        raise ValueError("Bilinmeyen kanal düzeni. --layout ile sırayı belirtin")
    return LAYOUTS[ch].split(), "inferred"


def inputs(source, folder, label, manual):
    if not source.is_dir():
        return decode_media(source, folder, label, manual)
    streams = {
        f.stem.upper(): f
        for f in source.iterdir()
        if f.suffix.lower() == ".wav" and f.stem.upper() in PAN
    }
    names = manual.upper().replace(",", " ").split() if manual else [k for k in PAN if k in streams]
    if not 1 <= len(names) <= 8 or len(names) != len(streams) or set(names) != set(streams):
        raise ValueError("Klasörde kanal etiketli WAV dosyaları gerekli")
    out = None
    for i, name in enumerate(names):
        data, _, _ = decode_media(streams[name], folder, label + name, None)
        if data.shape[1] != 1:
            raise ValueError("Kanal dosyaları mono olmalı")
        if out is None:
            out = np.memmap(
                folder / (label + ".pcm"), mode="w+", dtype="<i2", shape=(len(data), len(names))
            )
        if len(data) != len(out):
            raise ValueError("Kanal uzunlukları uyuşmuyor")
        out[:, i] = data[:, 0]
    return out, names, "files"


def decode_media(source, folder, label, manual):
    # Parse the PCM chunks written by FFmpeg, including extensible WAV on Python 3.11.
    path = folder / (label + ".wav")
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-guess_layout_max",
            "0",
            "-i",
            str(source.resolve()),
            "-map",
            "0:a:0",
            "-vn",
            "-ar",
            str(SR),
            "-t",
            "14401",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        check=True,
        timeout=1800,
    )
    with path.open("rb") as f:
        if f.read(12)[8:] != b"WAVE":
            raise ValueError("PCM dönüştürme hatası")
        channels = mask = 0
        while header := f.read(8):
            key, size = struct.unpack("<4sI", header)
            offset = f.tell()
            if key == b"fmt ":
                fmt, channels = struct.unpack("<HH", f.read(4))
                if fmt == 65534:
                    f.seek(offset + 20)
                    mask = struct.unpack("<I", f.read(4))[0]
            elif key == b"data" and 1 <= channels <= 8:
                frames = size // (channels * 2)
                if not 80 * MS <= frames <= 14400 * SR:
                    raise ValueError("Sahne veya video başına 80 ms ile 4 saat arası ses gerekli")
                return np.memmap(
                    path, mode="r", offset=offset, dtype="<i2", shape=(frames, channels)
                ), *layout(channels, mask, manual)
            f.seek(offset + size + size % 2)
    raise ValueError("1–8 kanal ses gerekli")


def mono(samples):
    return samples.astype("f") / 32768


def _run_bandit_chunk(chunk_data, work_dir, root, env):
    matrix = np.lib.format.open_memmap(
        work_dir / "input.npy", mode="w+", dtype="f", shape=chunk_data.shape
    )
    for i in range(chunk_data.shape[1]):
        matrix[:, i] = mono(chunk_data[:, i])
    del matrix
    subprocess.run(
        [
            runtime.interpreter("BANDIT") or sys.executable,
            "-P",
            str(Path(__file__).with_name("bandit.py")),
            str(root),
            str(work_dir),
        ],
        check=True,
        env=env,
    )


def separate(data, folder):
    root = os.environ.get("DUBLAJ_BANDIT")
    if not root:
        raise ValueError("DUBLAJ_BANDIT dizinini ayarla veya hazır müzik ve efekt kanallarını ver.")
    root = Path(root).expanduser().resolve()
    for name in (
        "msst/utils/settings.py",
        "weights/config_dnr_bandit_v2_mus64.yaml",
        "weights/checkpoint-multi_fixed.ckpt",
    ):
        if not (root / name).is_file():
            raise FileNotFoundError(name)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
    }
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    total, ch = data.shape
    chunk_len = 180 * SR
    overlap = 2 * SR
    with runtime.gpu():
        if total <= 300 * SR:
            _run_bandit_chunk(data, folder, root, env)
            return
        # Long gameplay video: separate in overlapping 3-minute chunks with linear crossfade.
        outputs = {
            (kind, i): np.lib.format.open_memmap(
                folder / f"{kind}-{i}.npy", mode="w+", dtype="f", shape=(total,)
            )
            for kind in ("speech", "music", "effects")
            for i in range(ch)
        }
        step = chunk_len - overlap
        pos = 0
        while pos < total:
            end = min(total, pos + chunk_len)
            with tempfile.TemporaryDirectory(dir=folder) as ctmp:
                cdir = Path(ctmp)
                _run_bandit_chunk(data[pos:end], cdir, root, env)
                for kind in ("speech", "music", "effects"):
                    for i in range(ch):
                        part = np.load(cdir / f"{kind}-{i}.npy", allow_pickle=False)
                        dst = outputs[(kind, i)]
                        if pos == 0:
                            dst[pos:end] = part
                        else:
                            fade = min(overlap, end - pos)
                            w = np.linspace(0.0, 1.0, fade, dtype="f")
                            dst[pos : pos + fade] = dst[pos : pos + fade] * (1.0 - w) + part[:fade] * w
                            if end - pos > fade:
                                dst[pos + fade : end] = part[fade:]
            if end >= total:
                break
            pos += step
        for arr in outputs.values():
            arr.flush()


def level(y):
    return round(float(10 * np.log10(1e-12 + np.mean(np.square(y)))), 3)


def channels(folder, args):
    data, labels, origin = inputs(args.media, folder, "scene", args.layout)
    n, ch = data.shape
    if ("M" in labels and len(labels) > 1) or set(labels) == {"LFE"}:
        raise ValueError("Mono M tek başına olmalı. LFE yalnızca ek bas kanalı olabilir.")
    if args.channel and (args.channel not in labels or args.channel == "LFE"):
        raise ValueError("Kanal adı sahnede yok veya LFE")
    if bool(args.music) != bool(args.effects):
        raise ValueError("Hazır müzik ve efekt kanallarını birlikte verin")
    method = "stems" if args.music else "bandit"
    provided = {"speech": data}
    if method == "bandit":
        separate(data, folder)
    else:
        for name, path in (("music", args.music), ("effects", args.effects)):
            other, names, _ = inputs(path, folder, name, args.layout)
            if names != labels or abs(len(other) - n) > 20 * MS:
                raise ValueError("Hazır kanallar aynı düzen ve sürede olmalı (±20 ms)")
            provided[name] = other

    def stream(name, i):
        if method == "stems":
            x = mono(provided[name][:n, i])
            return np.pad(x, (0, n - len(x)))
        return np.load(folder / f"{name}-{i}.npy", allow_pickle=False, mmap_mode="r")

    # Common attenuation retains spatial level differences between channels.
    peak = max(
        float(np.max(np.abs(stream(k, i))))
        for i in range(ch)
        for k in ("speech", "music", "effects")
    )
    scale = min(1, 0.99 / max(peak, 1e-8))
    tracks = []
    guide = np.zeros(n, "f")
    for i, name in enumerate(labels):
        keys = {}
        for kind in ("speech", "music", "effects"):
            x = stream(kind, i) * scale
            if name == "LFE" and method == "bandit":
                x = mono(data[:, i]) * scale if kind == "effects" else np.zeros(n, "f")
            keys[kind] = takes.save(sound.encode(x), check=False)["id"]
            if kind == "speech":
                power = level(x)
                if name != "LFE" and (not args.channel or name == args.channel):
                    guide += x
        tracks.append(SceneTrack(name=name, speech_db=power, **keys))
    if not any(t.name != "LFE" for t in tracks):
        raise ValueError("Konuşma kanalı yok")
    strongest = max((t for t in tracks if t.name != "LFE"), key=lambda t: t.speech_db)
    guide /= max(1, float(np.max(np.abs(guide))) / 0.98)
    return SceneMix(
        speech=takes.save(sound.encode(guide))["id"],
        tracks=tracks,
        method=method,
        layout_source=origin,
        channel=args.channel,
        dominant=strongest.name,
        duration_ms=round(n / MS),
    )


def samples(key):
    # Verify first. Scene stems are generated internally as canonical PCM16 mono.
    blob = takes.read(key)
    with wave.open(io.BytesIO(blob)) as f:
        if f.getparams()[:3] != (1, 2, SR) or len(blob) != 44 + 2 * f.getnframes():
            raise ValueError("Sahne kanalı PCM16 mono 48 kHz olmalı")
    return np.memmap(providers.home() / "takes" / (key + ".wav"), dtype="<i2", offset=44, mode="r")


def channel_levels(voices, start, end):
    window = slice(start * MS, end * MS)
    if not voices or any(
        start * MS >= len(track) or end * MS > len(track) + MS for track in voices.values()
    ):
        raise ValueError("Replik sahnenin dışında")
    return {name: level(mono(x[window])) for name, x in voices.items()}


def recut(project, marked=False):
    scene = project.scene_mix
    if not scene:
        raise ValueError("Sahne kanalları eksik")
    voices = {t.name: samples(t.speech) for t in scene.tracks if t.name != "LFE"}
    count = 0
    for c in project.cues:
        if c.locked or (marked and not c.marked):
            continue
        if c.end > scene.duration_ms:
            raise ValueError("Replik sahnenin dışında")
        window = slice(c.start * MS, c.end * MS)
        c.channel_db = channel_levels(voices, c.start, c.end)
        c.detected_channel = max(c.channel_db, key=c.channel_db.get)
        name = c.source_channel or scene.channel or c.detected_channel
        c.cut_span = (c.start, c.end)
        c.cut_channel = name
        c.source = takes.save(sound.encode(mono(voices[name][window])), check=False)["id"]
        count += 1
    if not count and marked:
        raise ValueError("Kesilecek açık işaretli replik yok")
    return project


def prepare(args, *, export=True):
    from . import video

    if args.out.exists():
        raise FileExistsError(args.out)
    lang = getattr(args, "language", "en") or "en"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        project = read_script(args.script) if args.script else None
        tracks = channels(folder, args)
        if not args.media.is_dir():
            stored_video = video.store(args.media)
            if stored_video is not None:
                tracks = tracks.model_copy(update=dict(video=stored_video))
        if project is None:
            path = folder / "speech.wav"
            path.write_bytes(takes.read(tracks.speech))
            cmd = [
                sys.executable,
                "-m",
                "dublaj",
                "transcribe",
                str(path),
                str(folder / "asr"),
                "--model",
                args.asr,
            ]
            if lang != "auto":
                cmd += ["--language", lang]
            subprocess.run(cmd, check=True)
            project = read_script(folder / "asr" / "project.json")
            project.title = args.media.stem[:120]
            for c in project.cues:
                c.source_text = c.text
        project.scene_mix = tracks
        project.source_language = "" if lang == "auto" else lang
        project = recut(Project.model_validate(project.model_dump()))
        if not export:
            return project
        args.out.mkdir(parents=True)
        (args.out / "project.json").write_text(project.model_dump_json(indent=2), encoding="utf8")
        (args.out / "dialogue.csv").write_text(table(project), encoding="utf8")
        for track in tracks.tracks:
            for name in ("speech", "music", "effects"):
                (args.out / (track.name + "_" + name + ".wav")).write_bytes(
                    takes.read(getattr(track, name))
                )
        return args.out / "project.json"
