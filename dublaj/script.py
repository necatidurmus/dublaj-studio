"""Portable project format. All cue positions are absolute, in milliseconds."""

import re
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VOICE = r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}$"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Profile(Record):
    mode: Literal["design", "voice", "prompt", "both"] = "design"
    reference: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    prompt: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    transcript: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def validate_mode(self):
        if self.mode in ("voice", "both") and not self.reference:
            raise ValueError("Ses referansı gerekli")
        if self.mode in ("prompt", "both") and not (self.prompt and self.transcript):
            raise ValueError("Örnek ve dökümü gerekli")
        return self


Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identifier = Annotated[str, Field(pattern=VOICE)]
Score = Annotated[int, Field(ge=0, le=100)]


def identity():
    return uuid.uuid4().hex


class Rule(Record):
    after: int = Field(ge=1, le=9)
    low: int = Field(default=0, ge=0, le=100)
    below: int = Field(ge=1, le=101)
    count: int = Field(ge=0, le=16)


class Session(Record):
    reuse_identical: bool = False
    mode: Literal["fill", "marked", "mix", "next"] = "fill"
    initial: int = Field(default=1, ge=1, le=16)
    accept: Score = 80
    cap: int = Field(default=12, ge=1, le=100)
    total_cap: int = Field(default=10000, ge=1, le=100000)
    common_note: str = Field(default="", max_length=1000)
    metric: Literal["technical", "human", "model", "jury"] = "technical"
    rules: list[Rule] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def valid_ranges(self):
        seen = set()
        for r in self.rules:
            if r.below <= r.low:
                raise ValueError("Geçersiz puan aralığı")
            for n in range(r.low, r.below):
                if (r.after, n) in seen:
                    raise ValueError("Aynı turda puan aralıkları çakışıyor")
                seen.add((r.after, n))
        if self.initial > self.cap:
            raise ValueError("Aday sınırı ilk turdan küçük")
        return self


SpeakerModel = Literal["camp", "ecapa", "wavlm"]
SPEAKER_MODELS = ("camp", "ecapa", "wavlm")


class JuryOptions(Record):
    phase: Literal["source", "screen", "final"] = "screen"
    scope: Literal["mission", "cutscene"] = "mission"
    speakers: tuple[SpeakerModel, ...] = Field(default=SPEAKER_MODELS, min_length=1, max_length=3)
    marked: bool = False
    top_k: int | None = Field(default=None, ge=1, le=16)
    asr: Literal["large-v3", "large-v3-turbo", "medium"] = "large-v3"
    model: Literal["moss4", "moss8"] = "moss8"
    cap: Literal[1, 2, 4, 8, 16] = 16
    precision: Literal["native", "auto", "nf4"] = "auto"

    @model_validator(mode="after")
    def unique_models(self):
        if len(self.speakers) != len(set(self.speakers)):
            raise ValueError("Aynı model iki kez seçilemez")
        self.speakers = tuple(m for m in SPEAKER_MODELS if m in self.speakers)
        return self


class SpeakerMatch(Record):
    by_model: dict[SpeakerModel, float]
    target: float
    target_min: float
    rival: str | None = None
    rival_score: float | None = None
    margin: float | None = None
    margin_min: float


class JuryResult(Record):
    identity: SpeakerMatch | None = None
    models: tuple[SpeakerModel, ...] = ()
    scope: Literal["mission", "cutscene"] | None = None
    status: str = Field(max_length=80)
    pre_score: float | None = Field(default=None, ge=0, le=100)
    rank_score: float | None = Field(default=None, ge=0, le=100)
    moss_score: float | None = Field(default=None, ge=0, le=100)
    source: Digest
    audio: Digest
    start: int
    end: int
    speaker: str
    context: tuple[str, str, str, str]


class Candidate(Record):
    jury: JuryResult | None = None
    take_id: Identifier = Field(default_factory=identity)
    raw: Digest
    audio: Digest
    render_key: Digest
    parent: Identifier | None = None
    round: int = Field(ge=1)
    provider: str = Field(max_length=64)
    text: str = Field(max_length=1200)
    voice: str = Field(max_length=120)
    style: str = Field(default="", max_length=180)
    recipe: dict = Field(default_factory=dict)
    technical: Score | None = None
    model_score: float | None = Field(default=None, ge=0, le=100)
    model_note: str = Field(default="", max_length=2000)
    rating: Score | None = None
    note: str = Field(default="", max_length=2000)
    at_ms: int | None = Field(default=None, ge=0, le=300000)
    tags: list[Annotated[str, Field(max_length=80)]] = Field(default_factory=list, max_length=20)
    direction: str = Field(default="", max_length=5000)
    rejected: bool = False
    heard: bool = False
    resolved: bool = False
    stats: dict = Field(default_factory=dict)


Channel = Literal["M", "L", "R", "C", "LFE", "SL", "SR", "BL", "BR", "BC"]


class SceneTrack(Record):
    name: Channel
    speech: Digest
    music: Digest
    effects: Digest
    speech_db: float
    gain_db: float = Field(default=0, ge=-60, le=12)
    muted: bool = False


class VideoSource(Record):
    sha256: Digest
    ext: Literal[".mp4", ".mkv"] = ".mp4"
    codec: str = Field(default="", max_length=64)
    width: int = Field(default=0, ge=0, le=16384)
    height: int = Field(default=0, ge=0, le=16384)
    fps: float = Field(default=0.0, ge=0, le=240)
    duration_ms: int = Field(default=0, ge=0, le=14_400_000)


class SceneMix(Record):
    tracks: list[SceneTrack] = Field(min_length=1, max_length=8)
    layout_source: Literal["metadata", "manual", "inferred", "files"]
    speech: Digest
    method: Literal["bandit", "stems"]
    channel: Channel | None = None
    dominant: Channel
    duration_ms: int = Field(ge=80, le=14_400_000)
    video: VideoSource | None = None
    match_level: bool = True
    align: bool = True
    voice_db: float = Field(default=0, ge=-60, le=12)
    music_db: float = Field(default=0, ge=-60, le=12)
    effects_db: float = Field(default=0, ge=-60, le=12)
    duck_db: float = Field(default=4, ge=0, le=24)
    attack_ms: int = Field(default=60, ge=0, le=2000)
    release_ms: int = Field(default=240, ge=0, le=4000)
    peak_db: float = Field(default=-1, ge=-12, le=0)

    @model_validator(mode="after")
    def channels(self):
        labels = {t.name for t in self.tracks}
        if (
            ("M" in labels and len(labels) > 1)
            or len(labels) != len(self.tracks)
            or self.dominant not in labels
            or self.dominant == "LFE"
        ):
            raise ValueError("Kanal düzeni geçersiz")
        if self.channel and (self.channel not in labels or self.channel == "LFE"):
            raise ValueError("Konuşma kanalı geçersiz")
        return self


class Cue(Record):
    source_channel: Channel | None = None
    detected_channel: Channel | None = None
    cut_channel: Channel | None = None
    cut_span: tuple[int, int] | None = None
    channel_db: dict[Channel, float] = Field(default_factory=dict)
    output_channel: Channel | None = None
    mix_mode: Literal["dub", "original", "mute"] = "dub"
    mix_gain_db: float = Field(default=0, ge=-60, le=12)
    mix_offset_ms: int = Field(default=0, ge=-300000, le=300000)
    mix_auto: bool = True
    intensity: Literal["auto", "calm", "intense"] = "auto"
    s3_voice: str | None = Field(default=None, pattern=VOICE)
    cue_id: Identifier | None = None
    source_text: str = Field(default="", max_length=3000)
    source: Digest | None = None
    candidates: list[Candidate] = Field(default_factory=list, max_length=200)
    selected: Identifier | None = None
    locked: bool = False
    marked: bool = False
    parent_id: Identifier | None = None
    steps: int = Field(default=28, ge=4, le=80)
    cfg: float = Field(default=2, ge=0.5, le=5)
    count: int | None = Field(default=None, ge=1, le=16)
    max_speed: float | None = Field(default=None, ge=1, le=1.3)
    direction: str = Field(default="", max_length=1000)

    def current(self):
        return next((a for a in self.candidates if a.take_id == self.selected), None)

    take: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    style: str = Field(default="", max_length=180, pattern=r"^[^()\r\n]*$")
    start: int = Field(ge=0)
    end: int = Field(gt=0, le=14_400_000)
    speaker: str = Field(default="Anlatıcı", min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=1200)
    voice: str | None = Field(default=None, pattern=VOICE)

    @model_validator(mode="after")
    def interval(self):
        if not 80 <= self.end - self.start <= 300000:
            raise ValueError("Replik süresi 80 ms ile 5 dakika arasında olmalı.")
        if len({a.take_id for a in self.candidates}) != len(self.candidates):
            raise ValueError("Yinelenen aday")
        if self.parent_id and not any(a.take_id == self.parent_id for a in self.candidates):
            raise ValueError("Önceki aday bulunamadı")
        if self.selected and not self.current():
            raise ValueError("Seçilen aday bulunamadı")
        if self.locked and (
            not self.current() or self.current().rejected or self.text != self.current().text
        ):
            raise ValueError("Onaylı adayın kilidini açın")
        return self


class Project(Record):
    scene_mix: SceneMix | None = None
    source_language: str = Field(default="", max_length=16)
    s3_gateway: Literal["openrouter", "fish"] = "openrouter"
    s3_model: str = Field(
        default="fish-audio/s3-pro:free",
        min_length=1,
        max_length=160,
        pattern=r"^[A-Za-z0-9_./:-]+$",
    )
    s3_voice: str | None = Field(default=None, pattern=VOICE)
    s3_prompt: bool = False
    version: Literal[1] = 1
    project_id: Identifier = Field(default_factory=identity)
    session: Session = Field(default_factory=Session)
    model: str = Field(default="", max_length=160, pattern=r"^[A-Za-z0-9_./:-]*$")
    title: str = Field(min_length=1, max_length=120)
    provider: Literal["hybrid", "vox", "piper", "api", "openrouter", "fish", "elevenlabs"] = "vox"
    tagged: bool = False
    profiles: dict[str, Profile] = Field(default_factory=dict, max_length=100)
    voice: str = Field(default="default", pattern=VOICE)
    cues: list[Cue] = Field(min_length=1, max_length=10000)
    max_speed: float = Field(default=1.15, ge=1, le=1.3)

    @model_validator(mode="after")
    def timeline(self):
        for c in self.cues:
            if not c.cue_id:
                c.cue_id = identity()
        if self.scene_mix:
            channels = {t.name for t in self.scene_mix.tracks} - {"LFE"}
            for c in self.cues:
                if any(
                    x and x not in channels
                    for x in (c.source_channel, c.cut_channel, c.detected_channel, c.output_channel)
                ):
                    raise ValueError("Sahne düzeninde bu konuşma kanalı yok")
                if c.end > self.scene_mix.duration_ms:
                    raise ValueError("Replik sahnenin dışında")
        seen_cues = set()
        for c in self.cues:
            if c.cue_id in seen_cues:
                raise ValueError(f"Yinelenen replik kimliği: {c.cue_id}")
            seen_cues.add(c.cue_id)
        if any(b.start < a.start for a, b in zip(self.cues, self.cues[1:])):
            raise ValueError("Başlangıç zamanlarını sıralayın.")
        return self


def millis(t):
    h, m, s, ms = map(int, re.split(r"[:,.]", t))
    if s >= 60 or m >= 60:
        raise ValueError("Geçersiz zaman kodu")
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def stamp(ms):
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def parse_srt(body):
    cleaned = body.lstrip("\ufeff").replace("\r", "").strip()
    if not cleaned:
        raise ValueError("SRT dosyası boş.")
    blocks = re.split(r"\n[ \t]*\n+", cleaned)
    if len(blocks) > 10000:
        raise ValueError(
            f"SRT en fazla 10.000 replik içerebilir (dosyada {len(blocks)} blok var). Dosyayı bölerek içe aktarın."
        )
    cues = []
    ts = r"(\d{1,2}:\d{2}:\d{2}[,.]\d{3})"
    for i, block in enumerate(blocks, 1):
        lines = block.strip().splitlines()
        if lines and lines[0].strip().isdigit():
            lines.pop(0)
        m = re.fullmatch(ts + r"\s*-->\s*" + ts, lines[0].strip()) if lines else None
        if not m:
            raise ValueError(
                f"{i}. SRT bloğu okunamadı. Zaman satırı '00:00:00,000 --> 00:00:02,000' biçiminde olmalı."
            )
        start, end = millis(m[1]), millis(m[2])
        if end <= start:
            raise ValueError(f"{i}. SRT bloğu: Bitiş zamanı başlangıçtan büyük olmalı.")
        if not 80 <= end - start <= 300000:
            raise ValueError(
                f"{i}. SRT bloğu: Replik süresi 80 ms ile 300.000 ms arasında olmalı (mevcut: {end - start} ms)."
            )
        text = " ".join(x.strip() for x in lines[1:]).strip()
        if not text:
            raise ValueError(f"{i}. SRT bloğu: Replik metni boş olamaz.")
        name = re.match(r"^\[([^\]]{1,80})\]\s*", text)
        spoken = text[name.end() :].strip() if name else text
        if not spoken:
            raise ValueError(f"{i}. SRT bloğu: Konuşmacı etiketinden sonraki metin boş olamaz.")
        cues.append(
            Cue(
                start=start,
                end=end,
                speaker=name[1] if name else "Anlatıcı",
                text=spoken,
            )
        )
    return cues


def as_srt(project):
    return "\n".join(
        f"{i}\n{stamp(c.start)} --> {stamp(c.end)}\n[{c.speaker}] {c.text}\n"
        for i, c in enumerate(project.cues, 1)
    )
