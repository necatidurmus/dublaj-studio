"""Offline contracts for versioning, casting, archive transfer and synthesis budgeting."""

import pytest
from fastapi.testclient import TestClient

from dublaj import engine, jury, providers, session, takes
from dublaj import workspace as ws
from dublaj.script import Candidate, Cue, Profile, Project
from dublaj.web import create_app


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("DUBLAJ_HOME", str(tmp_path))
    return Project(
        title="Sahne",
        cues=[
            Cue(cue_id="one", start=0, end=2000, text="Merhaba", speaker="İPEK"),
            Cue(cue_id="two", start=2100, end=3400, text="Merhaba", speaker="İPEK"),
        ],
    )


def test_history_is_immutable(project):
    first = ws.snapshot(ws.Snapshot(project=project, label="ilk"))
    project.title = "Yeni"
    ws.snapshot(ws.Snapshot(project=project))
    assert [r["title"] for r in ws.versions()] == ["Yeni", "Sahne"]
    assert ws.restore(first["id"]).title == "Sahne"
    assert "content" not in ws.versions()[0]


def character(name, ref="a", aliases=None):
    return ws.create_character(
        ws.Character(
            name=name,
            aliases=aliases or [],
            s3_voice="voice1",
            profile=Profile(mode="voice", reference=ref * 64),
        )
    )["id"]


def test_aliases_preserve_manual_choices_and_approval(project):
    a, b = project.cues
    b.voice = "manual"
    one = character("Ekin", aliases=["ipek"])
    two = character("Diğer", "b", ["İpek"])
    choices = ws.Casting(project=project, characters=[one, two])
    report = ws.suggest(choices)
    assert report["skipped"] == 1
    assert not report["rows"][0]["reliable"]
    choices.characters = [one]
    assert ws.suggest(choices)["rows"][0]["character"] == one
    with pytest.raises(ValueError):
        ws.assign(ws.Assignment(project=project, choices={"two": one}))
    a.candidates.append(
        Candidate(
            take_id="old",
            raw="c" * 64,
            audio="d" * 64,
            render_key=session.key(project, a),
            round=1,
            provider="vox",
            voice="default",
            text=a.text,
            rating=73,
            note="Son hece",
        )
    )
    a.selected = "old"
    result = ws.assign(ws.Assignment(project=project, choices={"one": one}))
    assert result.cues[0].speaker == "Ekin" and a.speaker == "İPEK"
    assert result.cues[0].current().note == "Son hece"
    assert result.cues[0].current().rating == 73
    assert result.profiles[result.cues[0].voice].reference == "a" * 64
    a.locked = True
    assert ws.suggest(choices)["rows"] == []
    with pytest.raises(ValueError):
        ws.assign(ws.Assignment(project=project, choices={"one": one}))


def test_matching_uses_source_and_requires_competition(project, monkeypatch):
    first = ws.create_character(ws.Character(name="İpek", profile=Profile(), original="e" * 64))[
        "id"
    ]
    second = character("Bora", "b")

    def fake(stage, requests, options, *args):
        assert stage == "speaker" and requests["e" * 64] is None
        return {
            k: {m: [0, 1] if k == "b" * 64 else [1, 0] for m in options.speakers} for k in requests
        }

    monkeypatch.setattr(jury, "evaluate", fake)
    project.cues[0].source = "c" * 64
    request = ws.Casting(project=project, characters=[first], audio=True)
    rows = ws.suggest(request)["rows"]
    assert not rows[0]["reliable"] and rows[1]["character"] is None
    request.characters.append(second)
    result = ws.suggest(request)["rows"][0]
    assert result["reliable"] and result["margin"] == 1 and result["rival"] == second
    project.cues[0].speaker = "Bora"
    assert not ws.suggest(request)["rows"][0]["reliable"]


def test_archive_roundtrip_and_inspection(project):
    with TestClient(create_app(0), base_url="http://localhost") as client:
        res = client.post("/api/pack", json=project.model_dump())
        assert res.status_code == 200
        files = {"archive": ("private.zip", res.content, "application/zip")}
        assert client.post("/api/unpack", files=files).status_code == 415
        restored = client.post("/api/unpack", files=files, headers={"X-Studio-Upload": "1"})
        assert restored.json() == project.model_dump(mode="json")
    with TestClient(create_app(0, project), base_url="http://localhost") as client:
        for name in ("assign", "cast", "versions", "characters", "pack", "unpack"):
            assert client.post("/api/" + name, json={}).status_code == 403


def test_duplicate_budget_and_direction(project):
    project.provider = "openrouter"
    project.s3_prompt = True
    project.session.initial = 2
    assert session.plan(project)["remote_calls"] == 4
    project.session.reuse_identical = True
    plan = session.plan(project)
    assert (
        plan["total"] == 4
        and plan["synthesis_calls"] == plan["remote_calls"] == plan["reference_calls"] == 2
    )
    assert plan["items"][1]["reuse_from"] == 0
    project.cues[1].direction = "Yavaş"
    assert session.plan(project)["remote_calls"] == 4
    project.cues[1].direction = ""
    project.session.mode = "marked"
    for c in project.cues:
        c.marked = True
    assert session.plan(project)["reused"] == 0


def test_reuse_refits_and_never_falls_back_to_service(project, monkeypatch, tmp_path):
    project.session.reuse_identical = True
    items = session.plan(project)["items"]
    calls = []
    monkeypatch.setattr(providers, "speak", lambda *args: calls.append(1))
    monkeypatch.setattr(takes, "save", lambda data: {"id": "a" * 64})
    monkeypatch.setattr(takes, "read", lambda key: b"cached")
    monkeypatch.setattr(
        session, "assess", lambda c, data, limit: ("b" * 64, {"window_ms": c.end - c.start}, 95)
    )

    def generate(n):
        return engine.generate(project, project.cues[n], items[n], tmp_path, lambda _: True, n)

    with pytest.raises(FileNotFoundError):
        generate(1)
    assert not calls
    a, b = generate(0), generate(1)
    assert len(calls) == 1 and a.raw == b.raw and a.take_id != b.take_id
    assert a.stats["window_ms"] == 2000 and b.stats["window_ms"] == 1300
