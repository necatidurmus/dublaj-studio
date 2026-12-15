import io
import json
import os
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from dublaj import catalog, engine, exchange, moss, providers, queue, sound, vox
from dublaj.script import Cue, Profile, Project, as_srt, parse_srt
from dublaj.web import create_app, submit


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DUBLAJ_HOME", str(tmp_path))
    monkeypatch.setenv("DUBLAJ_MODELS", str(tmp_path / "models"))
    monkeypatch.setenv("DUBLAJ_TTS_URL", "http://127.0.0.1:7070/speech")
    monkeypatch.setenv("DUBLAJ_TTS_KEY", "fake-test-value")


@pytest.fixture
def spec():
    return Project(
        title="İlk sahne",
        provider="api",
        voice="alpha",
        cues=[
            Cue(start=0, end=300, text="Merhaba", speaker="Ada"),
            Cue(start=390, end=990, text="Bitti", speaker="Ada"),
        ],
    )


@pytest.fixture
def audio():
    return sound.encode(np.sin(np.arange(sound.SR * 6 // 10) * 0.12) * 0.7)


def test_parse(spec):
    assert [c.text for c in parse_srt(as_srt(spec))] == [c.text for c in spec.cues]
    spec.cues[0].text = "=1+1, eşit mi?"
    text = exchange.table(spec)
    assert "'=1+1" in text
    assert exchange.read_csv(text) == spec.cues
    assert len(exchange.turns(spec.cues)) == 1
    spec.cues[1].speaker = "Ali"
    assert len(exchange.turns(spec.cues)) == 2
    with pytest.raises(ValueError):
        Project(title="x", cues=list(reversed(spec.cues)))
    with pytest.raises(ValueError):
        Cue(start=5, end=2, text="bad")
    with pytest.raises(ValueError):
        Cue(start=0, end=200, text="x", voice="../x")


def test_silence_and_trim(audio):
    y = sound.decode(audio)
    with pytest.raises(ValueError):
        sound.prepare(sound.encode(y * 0), 100, 1.1)
    _, stat = sound.prepare(sound.encode(np.pad(y, (4800, 14400))), 600, 1)
    assert stat["trim_ms"] == 100 and stat["start_delta_ms"] == 10


def test_queue_api(monkeypatch, spec, audio):
    calls = []

    def fake_stream(method, url, **kw):
        calls.append(kw["json"])
        assert kw["headers"]["Authorization"] == "Bearer fake-test-value"
        return httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, content=audio))
        ).stream(method, url)

    monkeypatch.setattr(httpx, "stream", fake_stream)
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        assert "Dublaj" in client.get("/").text
        assert "fake-test-value" not in client.get("/api/config").text
        assert (
            client.post(
                "/api/jobs", json=spec.model_dump(), headers={"Origin": "https://elsewhere.test"}
            ).status_code
            == 403
        )
        assert client.post("/api/jobs", content="{}").status_code == 415
        assert client.post("/api/jobs", json=spec.model_dump()).status_code == 422
        result = client.post("/api/jobs", json=spec.model_dump(), headers={"X-Max-Calls": "2"})
        assert result.status_code == 202
        path = "/api/jobs/" + result.json()["id"]
        assert client.get(path + "/mix.wav").status_code == 409
        assert client.post(path + "/cancel", json={}).json()["state"] == "cancelled"
        assert (
            client.post(path + "/retry", json={}, headers={"X-Max-Calls": "2"}).json()["state"]
            == "queued"
        )
        assert queue.run_one()
        assert client.get(path).json()["state"] == "done"
        assert len(calls) == 2
        assert client.get(path + "/project").json() == spec.model_dump()
        report = client.get(path + "/report.json").json()["cues"]
        assert report[0]["speed"] == 1.15
        assert report[0]["end_delta_ms"] > 100 and report[1]["overlap_ms"] > 0
        with zipfile.ZipFile(io.BytesIO(client.get(path + "/bundle.zip").content)) as z:
            assert z.testzip() is None and "dialogue.csv" in z.namelist()
            assert "clips/00002.wav" in z.namelist()
        assert client.get(path + "/fingerprint").status_code == 422


def test_retry(spec, audio, monkeypatch, tmp_path):
    calls = []

    def synth(p, c):
        calls.append(c.text)
        if len(calls) == 2:
            raise RuntimeError("private")
        return audio

    monkeypatch.setattr(providers, "speak", synth)
    uid = submit(spec, max_calls=2)
    queue.run_one()
    assert queue.listing(uid)[0]["state"] == "failed" and "private" not in str(queue.listing())
    from dublaj import session

    retry_plan = session.plan(spec)
    retry_auth = session.authorization(spec, retry_plan, max_calls=1, allow_reference=False)
    assert queue.change(uid, "retry", auth=retry_auth, additional_calls=1)
    queue.run_one()
    assert calls == ["Merhaba", "Bitti", "Bitti"]
    assert queue.listing(uid)[0]["state"] == "done"
    spec.title = "x"
    with pytest.raises(ValueError):
        engine.render(spec, tmp_path / uid)


def test_claim(spec):
    ids = {queue.add(spec) for _ in range(12)}
    with ThreadPoolExecutor(4) as pool:
        claimed = list(pool.map(lambda _: queue.claim(), range(15)))
    assert set(x[0] for x in claimed if x) == ids and claimed.count(None) == 3
    with queue.db() as con:
        con.execute("UPDATE jobs SET touched=0")
    assert queue.claim() is None
    assert all(x["state"] == "failed" for x in queue.listing())


@pytest.mark.parametrize("mode", ["design", "voice", "prompt", "both"])
def test_profiles(spec, audio, mode):
    key = vox.store(audio)["id"]
    spec.profiles[spec.voice] = Profile(mode=mode, reference=key, prompt=key, transcript="Hello")
    c = spec.cues[0]
    c.style = "slow"
    assert vox.options(spec, c)["text"] == c.text
    spec.tagged = True
    kw = vox.options(spec, c)
    assert kw["text"] == "(slow)Merhaba"
    assert ("reference_wav_path" in kw) == (mode in ("voice", "both"))
    assert ("prompt_wav_path" in kw) == (mode in ("prompt", "both"))
    with pytest.raises(ValueError):
        Profile(mode="both", reference=key)
    with pytest.raises(ValueError):
        Profile(mode="voice", reference="../x")


def test_translate(spec, monkeypatch):
    def fake(kind, payload, limit):
        assert "Write new dialogue" in payload["messages"][0]["content"]
        return json.dumps(dict(choices=[dict(message=dict(content='["A","B"]'))]))

    monkeypatch.setattr(providers, "endpoint", fake)
    result = providers.translate(spec, "English", "write")
    assert result.cues[1].start == 390 and result.cues[0].text == "A"
    assert spec.cues[0].text == "Merhaba"
    spec.cues.pop()
    with pytest.raises(ValueError):
        providers.translate(spec, "English", "write")


def test_cut(spec, audio, tmp_path):
    source = tmp_path / "in file.wav"
    source.write_bytes(sound.encode(np.tile(sound.decode(audio), 2)))
    folder = tmp_path / "out"
    exchange.split(spec, source, folder, True)
    with wave.open(str(folder / "clips" / "00001.wav")) as w:
        assert w.getnframes() == 990 * sound.MS
    assert exchange.read_script(folder / "project.json").cues[0].text == "Merhaba Bitti"


def test_schedule():
    assert moss.budget(1, 1, 16) == 1
    assert moss.budget(60, 3, 16) == 16
    sizes = []

    def infer(batch):
        sizes.append(len(batch))
        if len(batch) > 2:
            raise MemoryError()
        return batch

    out = list(
        moss.schedule([(i, 1) for i in range(17)], infer, lambda: 60, lambda: None, MemoryError)
    )
    assert sizes[:4] == [16, 8, 4, 2] and sizes[-1] == 1
    assert [r[0] for batch in out for r in batch] == list(range(17))
    with pytest.raises(MemoryError):
        list(
            moss.schedule(
                [(1, 1)],
                lambda p: (_ for _ in ()).throw(MemoryError()),
                lambda: 0,
                lambda: None,
                MemoryError,
            )
        )


def test_catalog(tmp_path, monkeypatch):
    assert catalog.select("") == [] and catalog.select("0") == []
    assert catalog.select("1,3 1") == ["vox", "moss8"]
    with pytest.raises(ValueError):
        catalog.select("0,4")
    monkeypatch.setattr(catalog.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"corrupt"))
    with pytest.raises(ValueError):
        catalog.install("tr_TR-dfki-medium", tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not os.getenv("REAL_PIPER"), reason="opt-in local model")
def test_real(tmp_path, monkeypatch, spec):
    monkeypatch.setenv("DUBLAJ_MODELS", os.environ["REAL_PIPER"])
    spec.provider = "piper"
    spec.voice = "tr_TR-dfki-medium"
    assert engine.render(spec, tmp_path)["cues"][0]["duration_ms"] > 30
