"""Opt-in downloads. Only pinned files in the bundled catalog are accepted."""

import hashlib
import json
import os
import tempfile
import urllib.request
from pathlib import Path

catalog = json.loads(Path(__file__).with_name("catalog.json").read_text())
voices = catalog["voices"]
base = "https://huggingface.co/rhasspy/piper-voices"
terms = ["CC BY-NC-SA 4.0", "Lessac (see card)", "CC0", "CC0", "CC BY 4.0"]


def menu():
    print("0  Model indirme (temel Python paketleri internet veya yerel onbellek gerektirir)")
    for i, (name, entry) in enumerate(weights.items(), 1):
        gb = sum(f["size"] for f in entry["files"].values()) / 1e9
        print(f"{i}  {name}  {gb:.2f} GB  https://huggingface.co/{entry['repo']}")
    for i, (name, entry) in enumerate(voices.items(), 4):
        print(f"{i}  {name}  {entry['size'] / 1000000:.1f} MB  | Dataset: {terms[i - 4]}")
        print(f"   {base}/blob/{catalog['revision']}/{entry['path']}/MODEL_CARD")


def select(raw):
    values = raw.replace(",", " ").split()
    if not values or values == ["0"]:
        return []
    table = {str(i): k for i, k in enumerate([*weights, *voices], 1)}
    if not all(v in table for v in values):
        raise ValueError("Listeden numara secin")
    return list(dict.fromkeys(table[v] for v in values))


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def install(name, folder):
    info = voices[name]
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        moves = []
        for suffix, size, digest in [
            (".onnx.json", "config_size", "config_hash"),
            (".onnx", "size", "model_hash"),
        ]:
            dest = folder / (name + suffix)
            if dest.exists():
                if sha(dest) == info[digest]:
                    continue
                raise FileExistsError(f"Different file found. Move it before installing: {dest}")
            src = Path(tmp) / dest.name
            url = f"{base}/resolve/{catalog['revision']}/{info['path']}/{dest.name}?download=true"
            print("Downloading", dest.name, flush=True)
            with urllib.request.urlopen(url, timeout=90) as response, src.open("wb") as f:
                while block := response.read(1024 * 1024):
                    if f.tell() + len(block) > info[size]:
                        raise ValueError("Unexpected download size")
                    f.write(block)
            if src.stat().st_size != info[size] or sha(src) != info[digest]:
                raise ValueError("SHA-256 mismatch")
            moves.append((src, dest))
        for src, dest in moves:
            os.replace(src, dest)
    print("Verified", name)


weights = json.loads(Path(__file__).with_name("weights.json").read_text())
moss_source = (
    "https://github.com/OpenMOSS/MOSS-Audio/archive/66326e6e0db34f036c86a76ba005efa4830c69dd.zip"
)


def install_weights(name, folder):
    from huggingface_hub import snapshot_download

    entry = weights[name]
    dest = folder / name
    snapshot_download(
        entry["repo"],
        revision=entry["revision"],
        allow_patterns=list(entry["files"]),
        local_dir=dest,
    )
    for filename, item in entry["files"].items():
        path = dest / filename
        if path.stat().st_size != item["size"]:
            raise ValueError("Size mismatch: " + filename)
        digest = item["hash"]
        if len(digest) == 64:
            actual = sha(path)
        else:
            actual = hashlib.sha1(f"blob {item['size']}\0".encode() + path.read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError("Checksum mismatch: " + filename)
    print("Verified", name)
