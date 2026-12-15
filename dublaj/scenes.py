"""Independent listening room for an operator-supplied index. No synthesis or editing."""

import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import Field, model_validator

from .providers import home
from .script import Digest, Identifier, Record, Score


class Alternative(Record):
    audio: Digest
    label: str
    text: str = ""
    score: float | None = None


class Turn(Record):
    id: str = Field(min_length=1, max_length=160)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    speaker: str
    en: str = ""
    tr: str = ""
    score: float | None = None
    alternatives: list[Alternative] = Field(default_factory=list)


class Scene(Record):
    key: str = Field(min_length=1, max_length=240)
    mission: str
    name: str
    duration: float = Field(gt=0)
    en: Digest
    tr: Digest
    pick: str = ""
    previous: str = ""
    turns: list[Turn]

    @model_validator(mode="after")
    def validate_turns(self):
        if len({t.id for t in self.turns}) != len(self.turns):
            raise ValueError("Yinelenen sahne repliği")
        if any(t.start >= t.end or t.end > self.duration + 0.1 for t in self.turns):
            raise ValueError("Sahne zamanları geçersiz")
        return self


class Library(Record):
    library: Identifier
    scenes: list[Scene] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_keys(self):
        if len({s.key for s in self.scenes}) != len(self.scenes):
            raise ValueError("Yinelenen sahne")
        return self


class Review(Record):
    scene: str
    turn: str = ""
    candidate: Digest | None = None
    status: Literal["new", "review", "approved"] = "new"
    rating: Score | None = None
    note: str = Field(default="", max_length=4000)
    at: float | None = Field(default=None, ge=0)


def register(app: FastAPI, library: Library):
    base = home()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = base / "scene-feedback.sqlite"
    scenes = {s.key: s for s in library.scenes}
    choices = {
        (s.key, t.id): {a.audio for a in t.alternatives} for s in library.scenes for t in s.turns
    }
    media = {digest for s in library.scenes for digest in [s.en, s.tr]}
    with closing(sqlite3.connect(db)) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS feedback(
        library TEXT,scene TEXT,turn TEXT,candidate TEXT,body TEXT NOT NULL,
        PRIMARY KEY(library,scene,turn,candidate))""")
        con.commit()

    def belongs(r):
        if r.scene not in scenes:
            return False
        if not r.turn:
            return r.candidate is None
        options = choices.get((r.scene, r.turn))
        return options is not None and (r.candidate is None or r.candidate in options)

    @app.get("/api/scenes")
    def index():
        with closing(sqlite3.connect(db)) as con:
            items = [
                Review.model_validate_json(row[0])
                for row in con.execute(
                    "SELECT body FROM feedback WHERE library=?", (library.library,)
                )
            ]
        return {
            "library": library.library,
            "scenes": library.scenes,
            "reviews": [r for r in items if belongs(r)],
        }

    @app.get("/api/scenes/audio/{digest}")
    def audio(digest: str):
        if digest not in media:
            raise HTTPException(404)
        path = base / "scenes" / (digest + ".mp3")
        if not path.is_file() or path.is_symlink():
            raise HTTPException(404)
        return FileResponse(path, media_type="audio/mpeg")

    @app.post("/api/scenes/review")
    def save(review: Review):
        if not belongs(review):
            raise HTTPException(404, "Sahne, replik veya aday bulunamadı")
        if review.at is not None and review.at > scenes[review.scene].duration + 0.1:
            raise HTTPException(422, "Not sahnenin dışında")
        with closing(sqlite3.connect(db, timeout=10)) as con, con:
            con.execute(
                "INSERT OR REPLACE INTO feedback VALUES(?,?,?,?,?)",
                (
                    library.library,
                    review.scene,
                    review.turn,
                    review.candidate or "",
                    review.model_dump_json(),
                ),
            )
        return review
