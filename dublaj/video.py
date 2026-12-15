"""Lossless local video storage and dubbed audio muxing using bundled FFmpeg."""

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg

from . import providers
from .script import VideoSource

MP4_VIDEO_CODECS = {"h264", "hevc", "h265", "av1", "mpeg4", "mpeg2video"}


def _ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe(source: Path) -> dict | None:
    """Inspect media file via FFmpeg stderr. Returns video metadata dict or None if audio-only."""
    res = subprocess.run(
        [
            _ffmpeg(),
            "-nostdin",
            "-hide_banner",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(source.resolve()),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    info = res.stderr or ""
    # Skip attached cover art / mjpeg album art streams.
    video_match = None
    for line in info.splitlines():
        if "Video:" in line and "(attached pic)" not in line:
            m = re.search(r"Video:\s*([a-zA-Z0-9_]+)", line)
            if m:
                video_match = (m.group(1).lower(), line)
                break
    if not video_match:
        return None
    codec, line = video_match
    dim = re.search(r",\s*(\d{2,5})x(\d{2,5})\b", line)
    width, height = (int(dim.group(1)), int(dim.group(2))) if dim else (0, 0)
    fps_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:fps|tbr)", line)
    fps = round(float(fps_m.group(1)), 3) if fps_m else 0.0
    dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+)\.(\d+)", info)
    duration_ms = 0
    if dur_m:
        h, m_val, s, frac = dur_m.groups()
        frac_ms = round(float("0." + frac) * 1000)
        duration_ms = ((int(h) * 60 + int(m_val)) * 60 + int(s)) * 1000 + frac_ms
    return dict(codec=codec, width=width, height=height, fps=fps, duration_ms=duration_ms)


def store(source: Path) -> VideoSource | None:
    """Copy the video stream losslessly (without audio) into DUBLAJ_HOME/videos/<sha256><ext>."""
    meta = probe(source)
    if not meta:
        return None
    ext = ".mp4" if meta["codec"] in MP4_VIDEO_CODECS else ".mkv"
    directory = providers.home() / "videos"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def extract(target_path: Path, container_ext: str):
        cmd = [
            _ffmpeg(),
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(source.resolve()),
            "-map",
            "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-c:v",
            "copy",
        ]
        if container_ext == ".mp4":
            cmd += ["-movflags", "+faststart"]
        cmd.append(str(target_path))
        subprocess.run(cmd, check=True, timeout=1800, capture_output=True)

    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage = Path(tmp) / ("video" + ext)
        try:
            extract(stage, ext)
        except subprocess.CalledProcessError:
            if ext == ".mkv":
                raise
            ext = ".mkv"
            stage = Path(tmp) / ("video" + ext)
            extract(stage, ext)
        h = hashlib.sha256()
        with stage.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        digest = h.hexdigest()
        dest = directory / (digest + ext)
        if not dest.exists():
            os.replace(stage, dest)
    return VideoSource(
        sha256=digest,
        ext=ext,
        codec=meta["codec"],
        width=meta["width"],
        height=meta["height"],
        fps=meta["fps"],
        duration_ms=meta["duration_ms"],
    )


def resolve(video: VideoSource) -> Path:
    if not re.fullmatch(r"[a-f0-9]{64}", video.sha256) or video.ext not in (".mp4", ".mkv"):
        raise ValueError("Geçersiz video kimliği")
    return providers.home() / "videos" / (video.sha256 + video.ext)


def find_by_key(key: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Geçersiz video kimliği")
    base = providers.home() / "videos"
    for ext in (".mp4", ".mkv"):
        candidate = base / (key + ext)
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(key)


def verify(video: VideoSource, *, check_hash: bool = False) -> Path:
    p = resolve(video)
    if not p.is_file() or not p.stat().st_size:
        raise FileNotFoundError(p)
    if check_hash:
        h = hashlib.sha256()
        with p.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        if h.hexdigest() != video.sha256:
            raise ValueError("Video dosyası bozulmuş")
    return p


def mux(
    video: VideoSource,
    audio_path: Path,
    out_folder: Path,
    *,
    multichannel: bool = False,
) -> str:
    """Losslessly mux stored video stream with dubbed audio into out_folder/dubbed.<ext>."""
    video_path = verify(video)
    filename = "dubbed" + video.ext
    out_path = out_folder / filename
    tmp_path = out_folder / ("dubbed.tmp" + video.ext)
    bitrate = "512k" if multichannel else "320k"
    cmd = [
        _ffmpeg(),
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(video_path.resolve()),
        "-i",
        str(audio_path.resolve()),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        bitrate,
        "-ar",
        "48000",
    ]
    if video.ext == ".mp4":
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(tmp_path))
    try:
        subprocess.run(cmd, check=True, timeout=1800, capture_output=True)
        os.replace(tmp_path, out_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return filename
