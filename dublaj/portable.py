"""Private mobile project archives, independent from publishable audio bundles."""

import hashlib
import os
import shutil
import tempfile
import zipfile

from .providers import home
from .script import Project


def entries(p):
    sounds = set()
    refs = set()
    if p.scene_mix:
        sounds.add(p.scene_mix.speech)
        for track in p.scene_mix.tracks:
            sounds.update([track.speech, track.music, track.effects])
    for profile in p.profiles.values():
        refs.update([profile.reference, profile.prompt])
    for cue in p.cues:
        sounds.update([cue.source, cue.take])
        for a in cue.candidates:
            sounds.update([a.raw, a.audio])
    for directory, keys in (("takes", sounds), ("references", refs)):
        for key in sorted(keys - {None}):
            yield f"{directory}/{key}.wav", key


def verify(data, key):
    if hashlib.sha256(data).hexdigest() != key:
        raise ValueError("Ses özeti uyuşmuyor")


def pack(project, out):
    # Only include recordings referenced by this project. No directories or executable content.
    with tempfile.NamedTemporaryFile(dir=out.parent, delete=False) as f:
        name = f.name
    try:
        with zipfile.ZipFile(name, "w", allowZip64=True) as z:
            z.writestr("project.json", project.model_dump_json().encode())
            for path, key in entries(project):
                data = (home() / path).read_bytes()
                verify(data, key)
                z.writestr(path, data)
        try:
            os.link(name, out)
        except FileExistsError:
            raise
        except OSError:
            with open(name, "rb") as source, out.open("xb") as target:
                shutil.copyfileobj(source, target)
    finally:
        os.unlink(name)
    return dict(out=str(out), private=True)


def unpack(source, out):
    if out.exists():
        raise FileExistsError(f"Hedef dosya zaten var: {out}")
    try:
        z = zipfile.ZipFile(source)
    except zipfile.BadZipFile as exc:
        raise ValueError("Geçersiz veya bozuk özel proje paketi (ZIP okunamadı).") from exc
    with z:
        def read(name, limit):
            try:
                info = z.getinfo(name)
            except KeyError as exc:
                raise ValueError(f"Özel proje paketinde gerekli dosya eksik: {name}") from exc
            if info.file_size > limit:
                raise ValueError("Arşiv dosyası çok büyük")
            try:
                return z.read(name)
            except (zipfile.BadZipFile, RuntimeError, EOFError, OSError) as exc:
                raise ValueError(f"Özel proje paketindeki dosya bozuk: {name}") from exc

        p = Project.model_validate_json(read("project.json", 128 * 1024**2))
        for path, key in entries(p):
            data = read(path, 128 * 1024**2)
            verify(data, key)
            dest = home() / path
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if dest.exists():
                verify(dest.read_bytes(), key)
                continue
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
                f.write(data)
            os.replace(f.name, dest)
    with out.open("x", encoding="utf-8") as f:
        f.write(p.model_dump_json(indent=2))
    return dict(out=str(out), private=True)


def register(app):
    from pathlib import Path
    from typing import Literal

    from fastapi import File, Header, HTTPException, UploadFile
    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    @app.post("/api/pack")
    def download(project: Project):
        folder = Path(tempfile.mkdtemp(prefix="studio-pack-"))
        path = folder / "project-private.zip"
        try:
            pack(project, path)
            return FileResponse(
                path,
                media_type="application/zip",
                filename=path.name,
                background=BackgroundTask(shutil.rmtree, folder, ignore_errors=True),
            )
        except (ValueError, OSError, KeyError) as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(
                422, "Paket oluşturulamadı. Kayıtları, referansları ve boş alanı kontrol edin."
            ) from exc

    @app.post("/api/unpack")
    def upload(
        archive: UploadFile = File(..., description="Özel proje paketi (.zip)"),
        x_studio_upload: Literal["1"] = Header(
            ..., alias="X-Studio-Upload", description="Dosya yükleme onayı ('1')."
        ),
    ):
        _ = x_studio_upload
        try:
            with tempfile.TemporaryDirectory(prefix="studio-unpack-") as folder:
                out = Path(folder) / "project.json"
                unpack(archive.file, out)
                return Project.model_validate_json(out.read_bytes())
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:300]) from exc
        except (zipfile.BadZipFile, KeyError, RuntimeError, OSError, EOFError) as exc:
            raise HTTPException(
                422, "Proje paketi açılamadı. Dosya bütünlüğünü ve boş alanı kontrol edin."
            ) from exc
