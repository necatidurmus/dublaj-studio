"""Regression cases for the local editing endpoints. No external downloads or inference."""

import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dublaj import cutscene, sound, studio_tools, takes
from dublaj.script import Cue, Project, SceneMix, SceneTrack
from dublaj.web import create_app


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DUBLAJ_HOME", str(tmp_path))
    monkeypatch.setenv("DUBLAJ_MODELS", str(tmp_path / "models"))
    with TestClient(create_app(0), base_url="http://localhost") as client:
        yield client


def test_slices_and_auto_channel(local):
    def key(data):
        return takes.save(sound.encode(data))["id"]

    length = sound.SR
    signal = np.ones(length // 2) * 0.15
    silence = np.zeros_like(signal)
    left, right = key(np.r_[signal, silence]), key(np.r_[silence, signal])
    scene = SceneMix(
        method="stems",
        layout_source="manual",
        dominant="L",
        duration_ms=1000,
        speech=left,
        tracks=[
            SceneTrack(name=n, speech=k, music=k, effects=k, speech_db=-20)
            for n, k in (("L", left), ("R", right), ("LFE", left))
        ],
    )
    for start, name in [(0, "L"), (500, "R")]:
        result = local.post(
            "/api/channel-levels", json=dict(scene=scene.model_dump(), start=start, end=start + 500)
        )
        assert result.json()["channel"] == name
        assert "LFE" not in result.json()["levels"]
    part = local.get(f"/api/segment/{left}?start=30&end=60")
    assert part.status_code == 200
    with wave.open(io.BytesIO(part.content)) as w:
        assert w.getnframes() == 30 * sound.MS
    assert local.get(f"/api/segment/{left}?start=91&end=72").status_code == 422


def test_local_component_requires_confirmation(local, monkeypatch):
    seen = []
    monkeypatch.setattr(studio_tools, "install", seen.append)
    monkeypatch.setattr(studio_tools, "inventory", lambda: {"items": []})
    assert local.post("/api/component", json={"name": "vox"}).status_code == 422
    assert local.post("/api/component", json={"name": "other", "confirm": True}).status_code == 422
    assert not seen
    assert local.post("/api/component", json={"name": "vox", "confirm": True}).status_code == 200
    assert seen == ["vox"]


def test_inspection_disables_processing():
    project = Project(title="Archive", cues=[Cue(text="A", start=0, end=600)])
    with TestClient(create_app(0, project), base_url="http://localhost") as client:
        for route in ("component", "prepare-scene", "channel-levels"):
            assert client.post("/api/" + route, json={}).status_code == 403


def test_preparation_choices(local, monkeypatch):
    headers = {"X-Studio-Upload": "1"}
    uploads = [("media", ("L.wav", b"left")), ("media", ("R.wav", b"right"))]

    def prepare(args, export):
        assert not export and args.media.is_dir()
        assert (args.media / "R.wav").read_bytes() == b"right"
        return Project(title="Scene", cues=[Cue(start=0, end=1000, text="Hello")])

    monkeypatch.setattr(cutscene, "prepare", prepare)
    assert local.post("/api/prepare-scene", files=uploads).status_code == 415
    assert local.post("/api/prepare-scene", files=uploads, headers=headers).status_code == 422
    response = local.post(
        "/api/prepare-scene",
        files=uploads,
        headers=headers,
        data={"allow_asr": "yes", "allow_bandit": "yes", "title": "Arrival"},
    )
    assert response.status_code == 200 and response.json()["title"] == "Arrival"
