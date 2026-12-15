"""Mix dialogue into discrete background channels. Preserve stems and use one shared ceiling."""

import struct
import tempfile
import wave
from contextlib import ExitStack

import numpy as np

from . import sound, takes
from .cutscene import BITS, MS, PAN, SR, level, mono, samples


def gain(db):
    return 10 ** (db / 20)


def window(y):
    try:
        return sound.bounds(y)
    except ValueError:
        return None


def placements(project, report):
    scene = project.scene_mix
    indices = {t.name: i for i, t in enumerate(scene.tracks)}
    items = []
    for cue, row in zip(project.cues, report, strict=True):
        row["mix_mode"] = cue.mix_mode
        if row.get("missing") or cue.mix_mode == "mute":
            continue
        channel = (
            cue.output_channel
            or cue.cut_channel
            or cue.source_channel
            or scene.channel
            or cue.detected_channel
            or scene.dominant
        )
        original = cue.mix_mode == "original"
        key = cue.source if original else cue.current().audio
        if not key:
            raise ValueError("Özgün kayıt bulunamadı")
        y = sound.decode(takes.read(key))
        span = window(y)
        if not span:
            row.update(review=True, silent=True)
            continue
        ref = sound.decode(takes.read(cue.source)) if cue.source and not original else y
        truth = window(ref)
        shift = 0
        correction = 0.0
        if cue.mix_auto and not original and truth:
            if scene.align:
                shift = truth[0] - span[0]
            if scene.match_level:
                correction = max(-9.0, min(9.0, level(ref[slice(*truth)]) - level(y[slice(*span)])))
        requested = (cue.start + cue.mix_offset_ms) * MS + shift
        pos = max(0, requested)
        start, end = pos + span[0], pos + span[1]
        db = correction + scene.voice_db + cue.mix_gain_db
        levels = sorted(cue.channel_db.values(), reverse=True)
        ambiguous = (
            len(levels) > 1
            and levels[0] - levels[1] < 3
            and not (cue.source_channel or scene.channel)
        )
        row.update(
            channel=channel,
            mix_gain_db=round(db, 2),
            mix_start_ms=round(pos / MS),
            mix_voice_start_ms=round(start / MS),
            mix_voice_end_ms=round(end / MS),
            mix_overrun_ms=max(0, round(end / MS) - cue.end),
            ambiguous_channel=ambiguous,
            mix_clamped=requested < 0,
            channel_muted=scene.tracks[indices[channel]].muted,
        )
        if ambiguous or requested < 0 or row["mix_overrun_ms"] or not truth or row["channel_muted"]:
            row["review"] = True
        if not row["channel_muted"]:
            items.append((pos, pos + len(y), start, end, indices[channel], key, gain(db), row))
    last = 0
    for _, _, start, end, _, _, _, row in sorted(items, key=lambda x: x[2]):
        row["mix_overlap_ms"] = round(max(0, last - start) / MS)
        if row["mix_overlap_ms"]:
            row["review"] = True
        last = max(last, end)
    return sorted(items, key=lambda x: x[0])


def envelope(scene, total, items):
    # Max across overlapping dialogue windows avoids doubling the background reduction.
    env = np.zeros((total + MS - 1) // MS + 1, "f")
    for _, _, start, end, *_ in items:
        a, b = start // MS, (end + MS - 1) // MS
        env[a:b] = 1
        lo = max(0, a - scene.attack_ms)
        hi = min(len(env), b + scene.release_ms)
        if a > lo:
            env[lo:a] = np.maximum(env[lo:a], np.arange(lo - a, 0) / scene.attack_ms + 1)
        if hi > b:
            env[b:hi] = np.maximum(env[b:hi], 1 - np.arange(hi - b) / scene.release_ms)
    return 10 ** (-scene.duck_db * env / 20)


def blocks(scene, total, items, beds):
    duck = envelope(scene, total, items)
    pan = np.array([PAN[t.name] for t in scene.tracks], "f")
    active = []
    idx = 0
    for lo in range(0, total, SR):
        hi = min(total, lo + SR)
        frames = np.zeros((hi - lo, len(beds)), "f")
        end = min(hi, len(beds[0][0]))
        if end > lo:
            level_curve = np.repeat(duck[lo // MS : (end + MS - 1) // MS], MS)[: end - lo]
            for i, (music, effects) in enumerate(beds):
                frames[: end - lo, i] = level_curve * (
                    mono(music[lo:end]) * gain(scene.music_db)
                    + mono(effects[lo:end]) * gain(scene.effects_db)
                )
        while idx < len(items) and items[idx][0] < hi:
            pos, stop, _, _, dest, key, amp, _ = items[idx]
            y = sound.decode(takes.read(key))
            for part, duration in ((y, 12), (y[::-1], 25)):
                n = min(duration * MS, len(y) // 4)
                part[:n] *= np.linspace(0, 1, n, dtype="f")
            active.append((pos, stop, dest, y, amp))
            idx += 1
        for pos, stop, dest, y, amp in active:
            first, last = max(pos, lo), min(stop, hi)
            if last > first:
                frames[first - lo : last - lo, dest] += y[first - pos : last - pos] * amp
        active = [x for x in active if x[1] > hi]
        for i, t in enumerate(scene.tracks):
            frames[:, i] *= 0 if t.muted else gain(t.gain_db)
        yield np.column_stack((frames, frames @ pan))


def pcm(samples):
    return (np.clip(samples, -1, 1) * 32767).round().astype("<i2").tobytes()


def multichannel_header(names, total):
    # WAVE_FORMAT_EXTENSIBLE interleaves speakers in channel-mask bit order.
    mask = sum(1 << k for k, label in BITS.items() if label in names)
    width = 2 * len(names)
    size = total * width
    return struct.pack(
        "<4sI4s4sIHHIIHHHHI16s4sI",
        b"RIFF",
        60 + size,
        b"WAVE",
        b"fmt ",
        40,
        65534,
        len(names),
        SR,
        SR * width,
        width,
        16,
        22,
        16,
        mask,
        bytes.fromhex("0100000000001000800000aa00389b71"),
        b"data",
        size,
    )


def mix(project, folder, report, *, allow_missing=False):
    scene = project.scene_mix
    names = [t.name for t in scene.tracks]
    beds = [(samples(t.music), samples(t.effects)) for t in scene.tracks]
    n = len(beds[0][0])
    if any(len(x) != n for pair in beds for x in pair) or round(n / MS) != scene.duration_ms:
        raise ValueError("Sahne kanallarının uzunlukları farklı")
    items = placements(project, report)
    total = max([n] + [x[1] for x in items])
    order = [name for name in BITS.values() if name in names]
    files = ["channel-" + name + ".wav" for name in names]
    peak = 0.0
    with tempfile.TemporaryFile(dir=folder) as raw, ExitStack() as stack:
        for block in blocks(scene, total, items, beds):
            peak = max(peak, float(np.max(np.abs(block))))
            raw.write(block.astype("<f4", copy=False).tobytes())
        raw.seek(0)
        scale = min(1, gain(scene.peak_db) / max(1e-10, peak))

        def wav(name, channels):
            f = stack.enter_context(wave.open(str(folder / name), "wb"))
            f.setparams((channels, 2, SR, 0, "NONE", "not compressed"))
            return f

        stereo = wav("mix.wav", 2)
        singles = [wav(name, 1) for name in files]
        multi = None
        if len(names) > 1:
            files.append("mix-multichannel.wav")
            multi = stack.enter_context((folder / files[-1]).open("wb"))
            multi.write(multichannel_header(names, total))
        while buf := raw.read(SR * (len(names) + 2) * 4):
            block = np.frombuffer(buf, "<f4").reshape(-1, len(names) + 2) * scale
            stereo.writeframesraw(pcm(block[:, -2:]))
            for i, f in enumerate(singles):
                f.writeframesraw(pcm(block[:, i]))
            if multi:
                multi.write(pcm(block[:, [names.index(k) for k in order]]))
    video_file = None
    video_missing = False
    if scene.video is not None:
        from . import video

        try:
            video_file = video.mux(scene.video, folder / "mix.wav", folder)
        except (FileNotFoundError, ValueError):
            if not allow_missing:
                raise
            video_missing = True
    return dict(
        input_order=names,
        output_order=order if multi else names,
        layout_source=scene.layout_source,
        channel_files=files,
        video_file=video_file,
        video_missing=video_missing,
        master_gain_db=round(float(20 * np.log10(scale)), 3),
        duration_ms=round(total / MS),
        extra_ms=round((total - n) / MS),
        peak_db=scene.peak_db,
    )
