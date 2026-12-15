"""Offline regression coverage for the queue, channel mapping and scene timeline."""

import hashlib
import struct
from types import SimpleNamespace

import numpy as np
import pytest

from dublaj import (
    cutscene,
    engine,
    jury,
    jury_models,
    portable,
    queue,
    scene_mix,
    session,
    sound,
    takes,
)
from dublaj.script import Cue, JuryOptions, Project, SceneMix, SceneTrack


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DUBLAJ_HOME", str(tmp_path))
    monkeypatch.setenv("DUBLAJ_MODELS", str(tmp_path / "models"))


def test_three_models_and_nearest_rival():
    all_models = JuryOptions().speakers
    assert set(all_models) == {"camp", "ecapa", "wavlm"}
    with pytest.raises(ValueError):
        JuryOptions(speakers=[])
    with pytest.raises(ValueError):
        JuryOptions(speakers=["camp", "camp"])
    cue = Cue(speaker="Ada", start=0, end=1800, text="Merhaba")
    for models in [all_models, ("ecapa", "wavlm"), ("camp",)]:

        def ref(x):
            return {k: [x, (1 - x * x) ** 0.5] for k in models}

        r = {"seconds": 1.8}
        reason = jury.speaker_check(
            cue, r, ref(1), {"Ada": ref(0.6), "Ekin": ref(0.57), "Deniz": ref(0.22)}, "cutscene"
        )
        assert reason == "konuşmacı farkı"
        assert r["identity"]["rival"] == "Ekin"
        assert r["margin"] == pytest.approx(0.03)
        assert set(r["identity"]["by_model"]) == set(models)
    paths = jury_models.required("medium", ("ecapa",))
    assert not any("campplus" in str(x) for x in paths)


def test_reference_location_and_digest(tmp_path):
    buf = b"reference"
    key = hashlib.sha256(buf).hexdigest()
    folder = tmp_path / "references"
    folder.mkdir()
    path = folder / (key + ".wav")
    path.write_bytes(buf)
    assert jury_models.recording(key, True) == buf
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        jury_models.recording(key, True)


def test_analysis_job_has_no_synthesis(monkeypatch):
    project = Project(title="Review", cues=[Cue(start=0, end=1000, text="Hello")])
    options = JuryOptions(phase="source", speakers=["camp"])
    uid = queue.add(project, options)
    assert queue.project(uid) == project

    def review(p, settings, folder, progress):
        assert settings == options and p == project
        assert progress(5)
        folder.mkdir()
        (folder / "project.json").write_text(p.model_dump_json())
        (folder / "report.json").write_text("{}")

    monkeypatch.setattr(jury, "run", review)
    monkeypatch.setattr(engine, "render", lambda *a: pytest.fail("Unexpected synthesis"))
    assert queue.run_one()
    result = queue.listing(uid)[0]
    assert (result["phase"], result["state"], result["done"]) == ("source", "done", 5)


def test_masks_and_permutations():
    assert cutscene.layout(5, 0x607, None)[0] == ["L", "R", "C", "SL", "SR"]
    assert cutscene.layout(5, 0, "C,L,R,SL,SR")[0] == ["C", "L", "R", "SL", "SR"]
    assert cutscene.layout(6, 0x3F, None)[0] == ["L", "R", "C", "LFE", "BL", "BR"]
    with pytest.raises(ValueError):
        cutscene.layout(3, 0, "L,L,C")
    header = scene_mix.multichannel_header(["C", "L", "R", "SL", "SR"], 48000)
    assert len(header) == 68
    assert struct.unpack_from("<I", header, 40)[0] == 0x607


def test_channel_handoff_and_manual_route(tmp_path):
    n = sound.SR

    def keep(y):
        return takes.save(sound.encode(y), check=False)["id"]

    empty = keep(np.zeros(n, "f"))
    left = keep(np.r_[np.full(n // 2, 0.2), np.zeros(n // 2)])
    right = keep(np.r_[np.zeros(n // 2), np.full(n // 2, 0.2)])
    tracks = [
        SceneTrack(
            name=name,
            speech={"L": left, "R": right}.get(name, empty),
            music=empty,
            effects=empty,
            speech_db=-10,
        )
        for name in ["C", "L", "R", "SL", "SR"]
    ]
    scene = SceneMix(
        speech=left,
        tracks=tracks,
        layout_source="manual",
        method="stems",
        dominant="L",
        duration_ms=1000,
    )
    p = Project(
        title="Sahne",
        scene_mix=scene,
        cues=[
            Cue(start=0, end=500, text="A", mix_mode="original"),
            Cue(start=500, end=1000, text="B", mix_mode="original"),
        ],
    )
    cutscene.recut(p)
    assert [c.cut_channel for c in p.cues] == ["L", "R"]
    p.cues[0].output_channel = "C"
    p.cues[1].mix_mode = "mute"
    assert session.plan(p)["total"] == 0
    assert ("takes/" + right + ".wav", right) in set(portable.entries(p))
    folder = tmp_path / "mix"
    report = engine.render(p, folder)
    assert report["missing"] == 0 and report["generated"] == 0
    assert report["scene"]["output_order"] == ["L", "R", "C", "SL", "SR"]
    assert np.max(sound.decode((folder / "channel-C.wav").read_bytes())) > 0.1
    assert not np.any(sound.decode((folder / "channel-R.wav").read_bytes()))
    p.cues[0].source_channel = "R"
    with pytest.raises(ValueError):
        session.validate_scene(p)
    p.cues[0].marked = True
    cutscene.recut(p, marked=True)
    assert p.cues[0].cut_channel == "R"


def test_overlapping_dialogue_does_not_double_ducking():
    args = SimpleNamespace(attack_ms=10, release_ms=0, duck_db=6)
    items = [(0, 0, 100 * sound.MS, 260 * sound.MS), (0, 0, 120 * sound.MS, 300 * sound.MS)]
    env = scene_mix.envelope(args, sound.SR, items)
    assert env[0] == env[300] == 1
    assert env[220] == pytest.approx(10 ** (-6 / 20))
