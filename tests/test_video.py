"""End-to-end tests for game video dubbing (lossless video preservation, cutscene mix, MP4 mux)."""

import subprocess
from types import SimpleNamespace

import imageio_ffmpeg
import numpy as np
import pytest
from fastapi.testclient import TestClient

from dublaj import cutscene, engine, queue, session, sound, takes, video
from dublaj.script import Candidate, Project
from dublaj.web import create_app, submit


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DUBLAJ_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DUBLAJ_MODELS", str(tmp_path / "models"))


def make_synthetic_video(path, audio_wav, duration_s=2.0):
    """Create a real synthetic MP4 (mpeg4 video + AAC stereo audio) using bundled FFmpeg."""
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=navy:s=320x180:r=25:d={duration_s}",
            "-i",
            str(audio_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def make_stereo_wav(path, left, right):
    import wave

    stereo = np.column_stack((left, right))
    pcm = (np.clip(stereo, -1, 1) * 32767).round().astype("<i2").tobytes()
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, sound.SR, 0, "NONE", "not compressed"))
        f.writeframes(pcm)


def test_video_dubbing_end_to_end_mix_and_api(tmp_path):
    t = np.arange(sound.SR * 2, dtype="f") / sound.SR
    speech_sig = np.sin(2 * np.pi * 440 * t) * 0.4
    music_sig = np.sin(2 * np.pi * 220 * t) * 0.15
    fx_sig = np.sin(2 * np.pi * 660 * t) * 0.1

    speech_wav = tmp_path / "speech.wav"
    music_wav = tmp_path / "music.wav"
    fx_wav = tmp_path / "effects.wav"
    make_stereo_wav(speech_wav, speech_sig, speech_sig)
    make_stereo_wav(music_wav, music_sig, music_sig)
    make_stereo_wav(fx_wav, fx_sig, fx_sig)

    game_video = tmp_path / "gameplay.mp4"
    make_synthetic_video(game_video, speech_wav, duration_s=2.0)

    # Probe detects video stream cleanly, returns None for audio-only WAV
    meta = video.probe(game_video)
    assert meta is not None and meta["width"] == 320 and meta["height"] == 180
    assert video.probe(speech_wav) is None

    # Prepare project from gameplay MP4 + pre-separated stems + CSV script (zero GPU models)
    script_csv = tmp_path / "lines.csv"
    script_csv.write_text(
        "cue_id,start_ms,end_ms,speaker,text\nV1,100,1500,Oyuncu,Merhaba oyun dünyası!\n",
        encoding="utf-8",
    )
    args = SimpleNamespace(
        media=game_video,
        music=music_wav,
        effects=fx_wav,
        script=script_csv,
        layout=None,
        channel=None,
        asr="medium",
        language="en",
        out=tmp_path / "prepared",
    )
    proj = cutscene.prepare(args, export=False)
    assert proj.scene_mix is not None
    assert proj.scene_mix.video is not None
    assert proj.scene_mix.video.ext == ".mp4"
    assert proj.scene_mix.video.width == 320 and proj.scene_mix.video.height == 180
    assert video.verify(proj.scene_mix.video, check_hash=True).is_file()

    # Attach dubbed Turkish candidate audio to cue V1 and run full mix job via queue
    dub_wav = sound.encode(np.sin(2 * np.pi * 520 * np.arange(sound.SR) / sound.SR) * 0.5)
    dub_key = takes.save(dub_wav)["id"]
    c = proj.cues[0]
    cand = Candidate(
        take_id="dub1",
        raw=dub_key,
        audio=dub_key,
        render_key=session.key(proj, c),
        round=1,
        provider="vox",
        text=c.text,
        voice="default",
    )
    c.candidates.append(cand)
    c.selected = "dub1"
    proj.session.mode = "mix"

    uid = submit(proj, max_calls=0)
    assert queue.run_one()
    assert queue.listing(uid)[0]["state"] == "done"

    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        # Original video streaming endpoint works for inline cue preview
        v_res = client.get(f"/api/videos/{proj.scene_mix.video.sha256}")
        assert v_res.status_code == 200 and v_res.headers["content-type"] == "video/mp4"

        # Job report includes video_file="dubbed.mp4"
        rep = client.get(f"/api/jobs/{uid}/report.json").json()
        assert rep["scene"]["video_file"] == "dubbed.mp4"
        assert rep["scene"]["video_missing"] is False

        # Dubbed MP4 artifact is downloadable and contains valid video + audio streams
        dl = client.get(f"/api/jobs/{uid}/dubbed.mp4")
        assert dl.status_code == 200 and dl.headers["content-type"] == "video/mp4"
        out_mp4 = tmp_path / "downloaded_dubbed.mp4"
        out_mp4.write_bytes(dl.content)
        out_meta = video.probe(out_mp4)
        assert out_meta is not None and out_meta["width"] == 320 and out_meta["height"] == 180

    # Missing stored video: preflight catches it; allow_missing falls back cleanly to audio-only mix
    video.resolve(proj.scene_mix.video).unlink()
    plan_missing = session.plan(proj)
    assert any(x["kind"] == "scene_video" and x["status"] == "missing" for x in plan_missing["asset_issues"])
    with pytest.raises(ValueError, match="Video kaynağı"):
        session.preflight(proj, plan_missing)

    audio_only_rep = engine.render(
        Project.model_validate(proj.model_dump()), tmp_path / "audio_fallback", allow_missing=True
    )
    assert audio_only_rep["scene"]["video_file"] is None
    assert audio_only_rep["scene"]["video_missing"] is True
    assert (tmp_path / "audio_fallback" / "mix.wav").is_file()
