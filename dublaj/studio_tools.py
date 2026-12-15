"""Local Studio utilities. Model installation is explicit and independent of a project."""

import csv
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

from fastapi import Header, HTTPException, Request
from fastapi.responses import Response
from filelock import FileLock, Timeout
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from . import catalog, cutscene, jury_models, moss, providers, runtime, sound, takes, vox
from .script import Record, SceneMix


class Window(Record):
    scene: SceneMix
    start: int
    end: int


class Component(Record):
    name: Literal["vox", "moss4", "moss8", "asr", "jury"]
    confirm: Literal[True]


def cards():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        output = subprocess.run(
            [exe, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            timeout=4,
            capture_output=True,
            check=True,
            text=True,
        )
        result = []
        for name, total, free in csv.reader(io.StringIO(output.stdout), skipinitialspace=True):
            gib = int(free) / 1024
            model = "moss8" if gib >= 12 else "moss4"
            result.append(
                dict(
                    name=name,
                    total=int(total),
                    free=int(free),
                    suggest=model,
                    precision=moss.precision(model, gib, "auto"),
                )
            )
        return result
    except (ValueError, OSError, subprocess.SubprocessError):
        return []


def installer():
    for base in (Path(__file__).resolve().parents[1], Path(sys.prefix).parent):
        if (
            (base / "dublaj/studio_tools.py").is_file()
            and (base / "install.py").is_file()
            and (base / "pyproject.toml").is_file()
        ):
            return base / "install.py"
    return None


def environment(stage, module):
    target = runtime.interpreter(stage)
    return bool(shutil.which(target)) if target else find_spec(module) is not None


def inventory():
    models = providers.models()
    root = next(x for x in (models, *models.parents) if x.exists())
    available = shutil.disk_usage(root).free
    items = []

    def item(name, paths, env, size=None, custom=False):
        missing = [
            path.name
            for path, expected in paths
            if not path.is_file()
            or not path.stat().st_size
            or (expected and path.stat().st_size != expected)
        ]
        items.append(
            dict(
                name=name,
                missing=missing,
                environment=env,
                bytes=size,
                installable=bool(installer()) and not custom and name != "bandit",
            )
        )

    for name, entry in catalog.weights.items():
        where = vox.model_path() if name == "vox" else models / name
        files = [(where / k, v["size"]) for k, v in entry["files"].items()]
        ok = environment("VOX", "voxcpm") if name == "vox" else environment("MOSS", "src")
        item(name, files, ok, sum(v for _, v in files), where != models / name)
    item(
        "jury",
        [(f, None) for f in jury_models.required("large-v3")],
        environment("JURY", "funasr"),
        custom=any(k.startswith("DUBLAJ_JURY_") and k != "DUBLAJ_JURY_PYTHON" for k in os.environ),
    )
    item("asr", [], environment("ASR", "whisper"))
    bandit = Path(os.getenv("DUBLAJ_BANDIT", models / "bandit")).expanduser()
    item(
        "bandit",
        [
            (bandit / f, None)
            for f in (
                "msst/utils/settings.py",
                "weights/checkpoint-multi_fixed.ckpt",
                "weights/config_dnr_bandit_v2_mus64.yaml",
            )
        ],
        bool(os.getenv("DUBLAJ_BANDIT")) and environment("BANDIT", "torch"),
    )
    return dict(gpu=cards(), free=available, items=items)


def install(name):
    source = installer()
    if not source:
        raise ValueError("Kaynak klasöründeki install.py gerekli.")
    state = inventory()
    selected = next(m for m in state["items"] if m["name"] == name)
    if not selected["installable"]:
        raise ValueError("Harici ortamın kurulumunu kendi dizininde yönet.")
    if selected["bytes"] and state["free"] < selected["bytes"] and len(selected["missing"]) > 0:
        raise ValueError("Model için yeterli boş alan bulunamadı.")
    base = providers.home()
    base.mkdir(exist_ok=True, parents=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
    }
    env["DUBLAJ_MODELS"] = str(providers.models())
    with FileLock(base / "installer.lock", timeout=0):
        subprocess.run(
            [sys.executable, str(source), "--component", name],
            cwd=source.parent,
            check=True,
            env=env,
            stdin=subprocess.DEVNULL,
        )


def upload_files(form, field, folder):
    uploads = [f for f in form.getlist(field) if isinstance(f, UploadFile) and f.filename]
    if not uploads:
        return None
    if len(uploads) > 8:
        raise ValueError("Tek seferde en fazla sekiz kanal seç.")
    directory = folder / field
    directory.mkdir()
    for file in uploads:
        suffix = Path(file.filename).suffix.lower()
        if field == "script":
            if len(uploads) > 1 or suffix not in {".csv", ".json", ".srt"}:
                raise ValueError("Tek bir SRT, CSV veya JSON dosyası gerekli.")
            path = directory / ("time" + suffix)
        elif len(uploads) == 1:
            if suffix not in {
                ".wav",
                ".flac",
                ".mov",
                ".mp4",
                ".mkv",
                ".mp3",
                ".ogg",
                ".m4a",
                ".webm",
                ".avi",
                ".aac",
            }:
                raise ValueError("Desteklenmeyen medya dosyası.")
            path = directory / ("input" + suffix)
        else:
            label = Path(file.filename).stem.upper()
            if label not in cutscene.PAN or suffix != ".wav":
                raise ValueError("Ayrı kanalları L.wav, R.wav, C.wav gibi adlandır.")
            path = directory / (label + ".wav")
        if path.exists():
            raise ValueError("Aynı kanal iki kez seçildi.")
        with path.open("xb") as out:
            shutil.copyfileobj(file.file, out, length=1024 * 1024)
    return path if len(uploads) == 1 else directory


def prepare_form(form):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        args = SimpleNamespace(
            **{
                name: upload_files(form, name, base)
                for name in ("media", "music", "effects", "script")
            }
        )
        if not args.media:
            raise ValueError("Sahne veya konuşma kaynağı gerekli.")
        args.channel = None
        args.layout = str(form.get("layout", "")).strip() or None
        args.asr = form.get("asr", "medium")
        args.language = str(form.get("language", "en")).strip() or "en"
        if args.asr not in ("base", "small", "medium", "large-v3", "large-v3-turbo"):
            raise ValueError("Whisper seçimini kontrol et.")
        if args.language not in ("en", "auto", "tr", "ja", "de", "fr", "es", "ru", "ko", "zh"):
            raise ValueError("Kaynak dil seçimini kontrol et.")
        if not args.script and form.get("allow_asr") != "yes":
            raise ValueError("Zaman dosyası veya Whisper onayı gerekli.")
        if not args.music and form.get("allow_bandit") != "yes":
            raise ValueError("Bandit için çalıştırma onayı gerekli.")
        args.out = base / "output"
        project = cutscene.prepare(args, export=False)
        title = str(form.get("title", "")).strip()
        if title:
            project.title = title[:120]
        return project


def register_tools(app, inspect):
    scene_busy = threading.Lock()

    @app.get("/api/segment/{key}")
    def segment(key: str, start: int, end: int):
        if not 0 <= start < end <= 14_400_000 or end - start > 300000:
            raise HTTPException(422, "Kesit zamanı geçersiz.")
        try:
            with wave.open(io.BytesIO(takes.read(key))) as f:
                if f.getparams()[:3] != (1, 2, sound.SR) or start * sound.MS >= f.getnframes():
                    raise ValueError("Kanal geçersiz")
                f.setpos(start * sound.MS)
                buf = io.BytesIO()
                with wave.open(buf, "wb") as out:
                    out.setparams((1, 2, sound.SR, 0, "NONE", "not compressed"))
                    out.writeframes(f.readframes((end - start) * sound.MS))
                return Response(buf.getvalue(), media_type="audio/wav")
        except (OSError, ValueError, wave.Error, EOFError):
            raise HTTPException(404, "Kanal bulunamadı.")

    if inspect:
        return

    @app.post("/api/channel-levels")
    def channel_levels(body: Window):
        if not 0 <= body.start <= body.end - 80 or body.end > body.scene.duration_ms:
            raise HTTPException(422, "Kesit zamanı geçersiz")
        try:
            voices = {
                t.name: cutscene.samples(t.speech) for t in body.scene.tracks if t.name != "LFE"
            }
            values = cutscene.channel_levels(voices, body.start, body.end)
            return dict(channel=max(values, key=values.get), levels=values)
        except (ValueError, OSError, wave.Error, EOFError):
            raise HTTPException(422, "Konuşma kanalı okunamadı.")

    @app.get("/api/equipment")
    def equipment():
        return inventory()

    @app.post("/api/component")
    def component(body: Component):
        try:
            install(body.name)
            return inventory()
        except Timeout:
            raise HTTPException(409, "Başka bir kurulum sürüyor.")
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(
                422, "Kurulum tamamlanamadı. Studio terminalindeki kurulum kaydını kontrol et."
            )

    @app.post(
        "/api/prepare-scene",
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["media"],
                            "properties": {
                                "media": {
                                    "type": "array",
                                    "items": {"type": "string", "format": "binary"},
                                    "description": "Sahne dosyası veya konuşma kanalları",
                                },
                                "music": {
                                    "type": "array",
                                    "items": {"type": "string", "format": "binary"},
                                    "description": "Hazır müzik katmanları (isteğe bağlı)",
                                },
                                "effects": {
                                    "type": "array",
                                    "items": {"type": "string", "format": "binary"},
                                    "description": "Hazır efekt katmanları (isteğe bağlı)",
                                },
                                "script": {
                                    "type": "string",
                                    "format": "binary",
                                    "description": "Zaman çizelgesi (.srt, .csv veya .json)",
                                },
                                "layout": {"type": "string", "description": "Kanal sırası (ör. C,L,R,SL,SR)"},
                                "asr": {
                                    "type": "string",
                                    "enum": ["base", "small", "medium", "large-v3", "large-v3-turbo"],
                                },
                                "language": {
                                    "type": "string",
                                    "enum": ["en", "auto", "tr", "ja", "de", "fr", "es", "ru", "ko", "zh"],
                                    "description": "Konuşma dili (varsayılan: en; otomatik için auto)",
                                },
                                "allow_asr": {"type": "string", "enum": ["yes"]},
                                "allow_bandit": {"type": "string", "enum": ["yes"]},
                                "title": {"type": "string"},
                            },
                        }
                    }
                },
            }
        },
    )
    async def prepare_scene(
        request: Request,
        x_studio_upload: Literal["1"] = Header(
            ..., alias="X-Studio-Upload", description="Dosya yükleme onayı ('1')."
        ),
    ):
        _ = x_studio_upload
        if not scene_busy.acquire(blocking=False):
            raise HTTPException(409, "Başka bir sahne hazırlanıyor.")
        try:
            async with request.form(max_files=25, max_fields=10) as form:
                return await run_in_threadpool(prepare_form, form)
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:300])
        except FileNotFoundError:
            raise HTTPException(
                422, "Ayrıştırıcı veya yerel model dosyası eksik. Modeller panelini kontrol et."
            )
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(
                422,
                "Ayrıştırma tamamlanamadı. Ses düzenini ve Studio terminalindeki kaydı kontrol et.",
            )
        finally:
            scene_busy.release()
