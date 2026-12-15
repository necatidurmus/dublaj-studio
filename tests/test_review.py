"""Offline review regressions. Never request a voice or a model."""

import pytest
from fastapi.testclient import TestClient

from dublaj import exchange, session
from dublaj.script import Candidate, Cue, Project, Session
from dublaj.web import create_app


@pytest.fixture
def project():
    c = Cue(cue_id="one", start=20, end=2500, text="Kıyıya geldik.")
    p = Project(
        title="İskele",
        cues=[c],
        session=Session(mode="next", metric="human", rules=[dict(after=2, below=70, count=4)]),
    )
    a = Candidate(
        raw="a" * 64,
        audio="b" * 64,
        render_key=session.key(p, c),
        round=2,
        take_id="a1",
        provider="vox",
        text=c.text,
        voice="default",
        rating=69,
        model_score=91,
        technical=100,
    )
    c.candidates.append(a)
    c.selected = a.take_id
    return p


def test_session(project):
    p = project
    c = p.cues[0]
    assert session.plan(p)["total"] == 4
    c.current().rating = 70
    assert session.plan(p)["total"] == 0
    c.current().rating = None
    assert session.plan(p)["items"][0]["reason"] == "unscored"
    p.session.metric = "model"
    assert session.plan(p)["items"][0]["reason"] == "accepted"
    p.session.mode = "marked"
    c.marked = True
    c.count = 3
    assert session.plan(p)["total"] == 3
    c.locked = True
    assert session.plan(p)["total"] == 0


def test_manual_does_not_pick_other_recordings(project):
    project.session.mode = "marked"
    project.cues[0].take = "c" * 64
    assert session.plan(project)["total"] == 0


def test_scores(project):
    s = "cue_id,take_id,score\none,a1,42"
    updated = exchange.merge_scores(project, s)["project"]
    assert updated.cues[0].current().model_score == 42
    assert updated.cues[0].current().rating == 69
    with pytest.raises(ValueError):
        exchange.merge_scores(project, s.replace("a1", "a2"))
    with pytest.raises(ValueError):
        exchange.merge_scores(project, s.replace("42", "101"))


def test_csv(project):
    s = "cue_id,target_text\none,Yeni"
    assert exchange.merge_csv(project, s)["project"].cues[0].selected is None
    project.cues[0].locked = True
    assert exchange.merge_csv(project, s)["skipped"] == ["one"]


def test_archive_disables_actions(project):
    with TestClient(create_app(2, project), base_url="http://localhost") as client:
        assert client.get("/api/config").json()["workers"] == 0
        for path in ("jobs", "rvc", "translate", "references", "takes", "jobs/id/retry"):
            assert client.post("/api/" + path, json={}).status_code == 403


def test_hybrid_routes_mixed_batch():
    p = Project(
        title="Üç replik",
        provider="hybrid",
        s3_voice="s3-id",
        cues=[
            Cue(text="Dur!", start=0, end=1500, style="angry"),
            Cue(text="Tamam.", start=1700, end=2600, style="calm"),
            Cue(text="Sessiz ol.", start=2800, end=4100),
        ],
    )
    plan = session.plan(p)
    assert plan["routes"] == {"vox": 2, "openrouter": 1}
    assert plan["items"][1]["voice"] == "s3-id"
    assert plan["reference_calls"] == 0 and plan["remote_calls"] == 1
    p.s3_prompt = True
    assert session.plan(p)["reference_calls"] == 1
    p.cues[1].intensity = "intense"
    assert session.plan(p)["remote_calls"] == 0
    p.cues[0].intensity = "calm"
    p.s3_gateway = "fish"
    p.s3_model = "s3-pro"
    assert session.plan(p)["routes"] == {"vox": 2, "fish": 1}
    assert session.plan(p)["reference_calls"] == 0
    p.cues[0].take = "a" * 64
    assert session.plan(p)["remote_calls"] == 0


def test_csv_intensity():
    rows = exchange.read_csv(
        "start_ms;end_ms;text;yoğunluk;s3_voice\n0;500;Dur;yoğun;abc\n550;950;Dur;sakin;xyz"
    )
    assert [c.intensity for c in rows] == ["intense", "calm"]
    assert len(exchange.turns(rows)) == 2
