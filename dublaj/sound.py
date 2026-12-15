"""PCM timeline. Never truncate a take to hide an overrun."""

import io
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np

SR = 48000
MS = SR // 1000


def encode(y, rate=SR):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(y, -1, 1) * 32767).round().astype("<i2").tobytes())
    return buf.getvalue()


def decode(data):
    with wave.open(io.BytesIO(data)) as f:
        ch = f.getnchannels()
        rate = f.getframerate()
        n = f.getnframes()
        if (
            ch not in (1, 2)
            or f.getsampwidth() != 2
            or not 8000 <= rate <= 96000
            or not 0 < n <= rate * 300
        ):
            raise ValueError("PCM16 WAV, 1-2 kanal, 8–96 kHz, en fazla 5 dakika gerekli.")
        raw = f.readframes(n)
        if len(raw) != 2 * n * ch:
            raise ValueError("Eksik WAV verisi")
    y = np.frombuffer(raw, "<i2").reshape(-1, ch).mean(1).astype("f") / 32768
    if rate != SR:
        y = np.interp(
            np.arange(round(len(y) * SR / rate)) * rate / SR, np.arange(len(y)), y
        ).astype("f")
    return y


def bounds(y):
    frame = SR // 100
    energy = np.mean(np.pad(y, (0, (-len(y)) % frame)).reshape(-1, frame) ** 2, axis=1)
    active = np.flatnonzero(energy > max(1e-6, energy.max() * 0.0004))
    if len(active) < 3:
        raise ValueError("Sessiz veya çok kısa kayıt")
    return int(active[0]) * frame, min(len(y), int(active[-1] + 1) * frame)


def prepare(data, slot, max_speed):
    y = decode(data)
    start, end = bounds(y)
    y = y[max(0, start - 10 * MS) : min(len(y), end + 20 * MS)]
    ratio = min(max_speed, len(y) / (slot * MS))
    if ratio > 1.01:
        args = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(SR),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-af",
            f"atempo={ratio:.6f}",
            "-f",
            "f32le",
            "pipe:1",
        ]
        y = np.frombuffer(
            subprocess.run(
                args,
                input=y.astype("<f4").tobytes(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=60,
                check=True,
            ).stdout,
            "<f4",
        )
    else:
        ratio = 1
    y = y * min(1, 0.94 / float(np.max(np.abs(y))))
    lo, hi = bounds(y)
    return encode(y), dict(
        start_delta_ms=round(lo / MS),
        end_delta_ms=round(hi / MS) - slot,
        trim_ms=round(start / MS),
        speed=round(ratio, 3),
        duration_ms=round(len(y) / MS),
    )


def mix(project, directory, report):
    # Stream in 1 s windows, including silence. Never allocate an entire long track.
    out = Path(directory) / "mix.wav"
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        active = []
        idx = 0
        clipped = 0
        total = max(max(c.end, c.start + r["duration_ms"]) for c, r in zip(project.cues, report))
        total = max(
            total,
            max(
                [0]
                + [
                    c.start
                    + ((Path(directory) / r["file"]).stat().st_size - 44 + 2 * MS - 1) // (2 * MS)
                    for c, r in zip(project.cues, report)
                    if r["file"]
                ]
            ),
        )
        for ms in range(0, total, 1000):
            buf = np.zeros(min(1000, total - ms) * MS, "f")
            while idx < len(report) and project.cues[idx].start < ms + 1000:
                r = report[idx]
                if not r["file"]:
                    idx += 1
                    continue
                active.append(
                    (
                        project.cues[idx].start * MS,
                        decode((Path(directory) / r["file"]).read_bytes()),
                    )
                )
                idx += 1
            for pos, y in active:
                a = pos - ms * MS
                lo = max(a, 0)
                hi = min(len(buf), a + len(y))
                if hi > lo:
                    buf[lo:hi] += y[lo - a : hi - a]
            active = [(pos, y) for pos, y in active if pos + len(y) > (ms + 1000) * MS]
            clipped += int(np.count_nonzero(abs(buf) > 1))
            f.writeframesraw((np.clip(buf, -1, 1) * 32767).round().astype("<i2").tobytes())
    return clipped
