"""Local project history and reusable cast. No audio or embeddings in the catalog."""

import sqlite3
import subprocess
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from pydantic import Field

from . import providers
from .script import Digest, Identifier, JuryOptions, Profile, Project, Record, identity

Name = Annotated[str, Field(min_length=1, max_length=80)]


class Snapshot(Record):
    project: Project
    label: str = Field(default="", max_length=120)


class Character(Record):
    name: Name
    aliases: list[Name] = Field(default_factory=list, max_length=30)
    profile: Profile
    original: Digest | None = None
    s3_voice: Identifier | None = None
    gateway: Literal["fish", "openrouter"] = "openrouter"


class Casting(Record):
    project: Project
    characters: list[Identifier] = Field(min_length=1, max_length=100)
    marked: bool = False
    audio: bool = False
    options: JuryOptions = Field(default_factory=JuryOptions)


class Assignment(Record):
    project: Project
    choices: dict[Identifier, Identifier] = Field(min_length=1, max_length=10000)
    marked: bool = False


@contextmanager
def database():
    root = providers.home()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "workspace.sqlite3", timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS versions (
            id TEXT PRIMARY KEY, project_id TEXT, title TEXT, label TEXT, saved TEXT,
            total INTEGER, approved INTEGER, content TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS characters (
            id TEXT PRIMARY KEY, content TEXT NOT NULL)""")
        yield db


def snapshot(data):
    key = identity()
    p = data.project
    with database() as db:
        db.execute(
            "INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)",
            (
                key,
                p.project_id,
                p.title,
                data.label,
                datetime.now(timezone.utc).isoformat(),
                len(p.cues),
                sum(c.locked for c in p.cues),
                p.model_dump_json(),
            ),
        )
    return {"id": key}


def versions():
    with database() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,project_id,title,label,saved,total,approved FROM versions ORDER BY rowid DESC"
            )
        ]


def restore(key: str):
    with database() as db:
        row = db.execute("SELECT content FROM versions WHERE id=?", (key,)).fetchone()
        if not row:
            raise ValueError("Sürüm bulunamadı")
        return Project.model_validate_json(row[0])


def create_character(data):
    key = identity()
    with database() as db:
        db.execute("INSERT INTO characters VALUES (?,?)", (key, data.model_dump_json()))
    return {"id": key}


def library():
    with database() as db:
        return {
            row[0]: Character.model_validate_json(row[1])
            for row in db.execute("SELECT id,content FROM characters ORDER BY rowid DESC")
        }


def selected(keys):
    bank = library()
    if not set(keys) <= bank.keys():
        raise ValueError("Kütüphanede bulunmayan karakter var")
    return {k: bank[k] for k in dict.fromkeys(keys)}


def normal(name):
    return " ".join(unicodedata.normalize("NFC", name).casefold().replace("i\u0307", "i").split())


def eligible(c, marked):
    return (not marked or c.marked) and not (
        c.locked or c.take or c.voice or c.s3_voice or c.mix_mode != "dub"
    )


def sample_key(ch):
    if ch.original:
        return ch.original
    if ch.profile.mode in ("voice", "both"):
        return ch.profile.reference
    if ch.profile.mode == "prompt":
        return ch.profile.prompt
    return None


def audio_matches(cues, bank, options):
    from . import jury

    # A recognition reference can be the original actor, independent of the dub voice.
    samples = {k: sample_key(ch) for k, ch in bank.items()}
    if not all(samples.values()):
        raise ValueError("Sesle eşleme için örneği olmayan karakterleri listeden çıkarın")
    sources = {c.source for c in cues if c.source}
    if not sources:
        return {}
    requests = dict.fromkeys(sources)
    for k, ref in samples.items():
        if ref not in requests:
            requests[ref] = None if bank[k].original else "reference"
    result = jury.evaluate("speaker", requests, options, lambda _: True, 0)
    if any(not all(m in result[r] for m in options.speakers) for r in samples.values()):
        raise ValueError("Karakter örneklerinden biri çözümlenemedi")
    import numpy as np

    keys = list(samples)
    matrices = {m: np.array([result[samples[k]][m] for k in keys]) for m in options.speakers}
    matches = {}
    for c in cues:
        if not c.source:
            continue
        item = result[c.source]
        if not all(m in item for m in options.speakers):
            continue
        scores = sum(matrices[m] @ item[m] for m in options.speakers) / len(options.speakers)
        if not np.isfinite(scores).all():
            continue
        order = np.argsort(-scores, kind="stable")
        best = keys[order[0]]
        target = float(scores[order[0]])
        rival = keys[order[1]] if len(order) > 1 else None
        margin = target - float(scores[order[1]]) if rival else None
        minimum, gap = jury.speaker_limits((c.end - c.start) < 1350, options.scope)
        reason = (
            "tek örnek"
            if rival is None
            else "düşük benzerlik"
            if target < minimum
            else "yakın sonuç"
            if margin < gap
            else "ses"
        )
        matches[c.cue_id] = dict(
            character=best,
            rival=rival,
            score=round(target, 4),
            margin=None if margin is None else round(margin, 4),
            reason=reason,
            reliable=reason == "ses",
        )
    return matches


def suggest(data: Casting):
    p = data.project
    bank = selected(data.characters)
    cues = [c for c in p.cues if eligible(c, data.marked)]
    aliases = {}
    for key, ch in bank.items():
        for name in [ch.name, *ch.aliases]:
            aliases.setdefault(normal(name), set()).add(key)
    matches = {}
    if data.audio:
        if p.scene_mix:
            from .session import validate_scene

            validate_scene(p.model_copy(update={"cues": cues}))
        opts = (
            data.options.model_copy(update={"scope": "cutscene"}) if p.scene_mix else data.options
        )
        matches = audio_matches(cues, bank, opts)
    rows = []
    for c in cues:
        names = aliases.get(normal(c.speaker), set())
        if data.audio:
            row = matches.get(
                c.cue_id,
                dict(
                    character=None,
                    reliable=False,
                    reason="analiz eksik" if c.source else "kaynak yok",
                ),
            )
            if row["character"] and names and row["character"] not in names:
                row.update(reliable=False, reason="ad ve ses farklı")
        else:
            row = dict(
                character=next(iter(names)) if len(names) == 1 else None,
                reliable=len(names) == 1,
                reason="ad" if len(names) == 1 else "ortak ad" if names else "eşleşme yok",
            )
        rows.append(dict(cue_id=c.cue_id, **row))
    return dict(rows=rows, skipped=len(p.cues) - len(rows))


def assign(data: Assignment):
    p = data.project.model_copy(deep=True)
    if p.provider not in ("vox", "hybrid"):
        raise ValueError("Karakter profili için Vox veya karma motoru seçin")
    bank = selected(data.choices.values())
    if len(set(p.profiles).union("cast_" + key for key in bank)) > 100:
        raise ValueError("Bir projede en fazla 100 ses profili saklanabilir")
    cues = {c.cue_id: c for c in p.cues}
    for cue_id, key in data.choices.items():
        c = cues.get(cue_id)
        if c is None or not eligible(c, data.marked):
            raise ValueError("Replik eksik, korumalı ya da elle atanmış")
        ch = bank[key]
        voice = "cast_" + key
        if voice in p.profiles and p.profiles[voice] != ch.profile:
            raise ValueError("Projede bu profil düzenlenmiş. Yeni bir karakter kartı kaydedin.")
        p.profiles[voice] = ch.profile
        c.speaker = ch.name
        c.voice = voice
        if p.s3_gateway == ch.gateway:
            c.s3_voice = ch.s3_voice
    return Project.model_validate(p.model_dump())


def register(app: FastAPI):
    def call(fn, arg):
        try:
            return fn(arg)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except (OSError, RuntimeError, subprocess.CalledProcessError, sqlite3.Error) as e:
            raise HTTPException(
                409, "Yerel arşivi, örnekleri ve seçilen model dosyalarını kontrol edin."
            ) from e

    app.get("/api/versions")(versions)
    app.get("/api/characters")(library)

    @app.post("/api/versions")
    def save(data: Snapshot):
        return call(snapshot, data)

    @app.get("/api/versions/{key}")
    def load(key: str):
        return call(restore, key)

    @app.post("/api/characters")
    def save_character(data: Character):
        return call(create_character, data)

    @app.post("/api/cast")
    def cast(data: Casting):
        return call(suggest, data)

    @app.post("/api/assign")
    def apply_cast(data: Assignment):
        return call(assign, data)
