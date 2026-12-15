"""Regression tests covering issues DS-01 through DS-21."""

import hashlib
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from dublaj import catalog, engine, providers, queue, session, sound, takes
from dublaj.script import Candidate, Cue, Project, Session
from dublaj.web import create_app, submit

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DUBLAJ_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DUBLAJ_MODELS", str(tmp_path / "models"))
    monkeypatch.setenv("DUBLAJ_TTS_URL", "http://127.0.0.1:7070/speech")
    monkeypatch.setenv("DUBLAJ_TTS_KEY", "secret-api-key-never-log")
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "fake")


@pytest.fixture
def tone():
    return sound.encode(np.sin(np.arange(sound.SR * 4 // 10) * 0.14) * 0.6)


def make_api_project(cues_count=3):
    return Project(
        title="API Test",
        provider="api",
        model="",
        voice="default",
        cues=[
            Cue(cue_id=f"QA{i}", start=i * 1000, end=i * 1000 + 600, text=f"Satır {i}", speaker="Ada")
            for i in range(cues_count)
        ],
    )


def test_ds01_budget_model_lock_503_and_legacy(monkeypatch, tone):
    calls = []

    def fake_stream(method, url, **kw):
        calls.append((url, kw["json"]))
        return httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, content=tone))
        ).stream(method, url)

    monkeypatch.setattr(httpx, "stream", fake_stream)
    saved = takes.save(tone)["id"]
    p = make_api_project(3)
    for c in p.cues:
        a = Candidate(
            raw=saved,
            audio=saved,
            render_key=session.key(p, c),
            round=1,
            provider="api",
            text=c.text,
            voice="default",
            recipe=session.recipe(p, c),
        )
        c.candidates.append(a)
        c.selected = a.take_id

    # Zero-call plan approved while DUBLAJ_TTS_MODEL=fake
    assert session.plan(p)["remote_calls"] == 0
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        res = client.post("/api/jobs", json=p.model_dump(), headers={"X-Max-Calls": "0"})
        assert res.status_code == 202
        uid = res.json()["id"]

    # Auth record must not contain secrets
    auth = queue.auth_info(uid)
    assert auth is not None
    assert "secret-api-key-never-log" not in str(auth)
    assert auth["routes"]["api"]["model"] == "fake"
    assert auth["max_calls"] == 0

    # Worker starts with a DIFFERENT model -> must make 0 calls and fail cleanly
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "alternate")
    assert queue.run_one()
    assert len(calls) == 0
    row = queue.listing(uid)[0]
    assert row["state"] == "failed"
    assert "model" in row["error"].lower() or "onay" in row["error"].lower()

    # Worker starts with same model -> 0 calls and succeeds
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "fake")
    retry_plan = session.plan(p)
    assert queue.change(
        uid,
        "retry",
        auth=session.authorization(p, retry_plan, max_calls=0, allow_reference=False),
        additional_calls=0,
    )
    assert queue.run_one()
    assert len(calls) == 0
    assert queue.listing(uid)[0]["state"] == "done"

    # 503 counts against budget and does NOT auto-refill on restart/requeue
    fresh = make_api_project(2)
    statuses = [503, 200]

    def flaky_stream(method, url, **kw):
        calls.append((url, kw["json"]))
        code = statuses.pop(0) if statuses else 200
        return httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(code, content=tone))
        ).stream(method, url)

    monkeypatch.setattr(httpx, "stream", flaky_stream)
    uid2 = submit(fresh, max_calls=1) if False else None
    assert uid2 is None
    uid2 = submit(make_api_project(1), max_calls=1)
    assert queue.run_one()
    assert queue.listing(uid2)[0]["state"] == "failed"
    assert queue.auth_info(uid2)["used_calls"] == 1
    assert len(calls) == 1
    # Requeueing without explicit new approval must NOT allow another call
    assert queue.change(uid2, "retry")
    assert queue.run_one()
    assert queue.listing(uid2)[0]["state"] == "failed"
    assert len(calls) == 1  # Still 1! Budget was NOT auto-refilled!

    # Legacy paid job without job_auth row is blocked; local mix without job_auth succeeds
    legacy_paid = make_api_project(1)
    legacy_uid = queue.add(legacy_paid)  # No auth row!
    assert queue.run_one()
    assert queue.listing(legacy_uid)[0]["state"] == "failed"
    assert len(calls) == 1

    local_mix = p.model_copy(deep=True)
    local_mix.session.mode = "mix"
    mix_uid = queue.add(local_mix)  # No auth row, 0 remote calls
    assert queue.run_one()
    assert queue.listing(mix_uid)[0]["state"] == "done"
    assert len(calls) == 1


def test_ds02_server_draft_conflict_and_isolation():
    p1 = make_api_project(1)
    p2 = make_api_project(1)
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        r1 = client.post(
            "/api/draft",
            json=p1.model_dump(),
            headers={"X-Draft-Base-Revision": "0", "X-Draft-Tab": "tabA"},
        )
        assert r1.status_code == 200 and r1.json()["revision"] == 1

        # Tab B loads rev 1 and updates to rev 2
        g = client.get(f"/api/draft/{p1.project_id}")
        assert g.status_code == 200 and g.headers["X-Draft-Revision"] == "1"
        p1_b = p1.model_copy(deep=True)
        p1_b.cues[0].text = "İkinci sekmedeki düzeltme"
        r2 = client.post(
            "/api/draft",
            json=p1_b.model_dump(),
            headers={"X-Draft-Base-Revision": "1", "X-Draft-Tab": "tabB"},
        )
        assert r2.status_code == 200 and r2.json()["revision"] == 2

        # Tab A tries to overwrite from stale rev 1 -> HTTP 409 conflict!
        p1_a = p1.model_copy(deep=True)
        p1_a.title = "Eski sekmeden başlık"
        r3 = client.post(
            "/api/draft",
            json=p1_a.model_dump(),
            headers={"X-Draft-Base-Revision": "1", "X-Draft-Tab": "tabA"},
        )
        assert r3.status_code == 409
        assert r3.json()["server_revision"] == 2
        assert r3.json()["server_project"]["cues"][0]["text"] == "İkinci sekmedeki düzeltme"

        # Server still holds Tab B's version untouched
        g2 = client.get(f"/api/draft/{p1.project_id}")
        assert g2.json()["cues"][0]["text"] == "İkinci sekmedeki düzeltme"

        # Different project_id does not conflict
        r_other = client.post(
            "/api/draft",
            json=p2.model_dump(),
            headers={"X-Draft-Base-Revision": "0", "X-Draft-Tab": "tabA"},
        )
        assert r_other.status_code == 200


def test_ds04_strict_csv_import_and_merge(tone):
    saved = takes.save(tone)["id"]
    p = make_api_project(2)
    p.cues[1].candidates.append(
        Candidate(
            take_id="locked_take",
            raw=saved,
            audio=saved,
            render_key=session.key(p, p.cues[1]),
            round=1,
            provider="api",
            text=p.cues[1].text,
            voice="default",
        )
    )
    p.cues[1].selected = "locked_take"
    p.cues[1].locked = True
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        # Unquoted comma in import -> 422 with line number
        r1 = client.post(
            "/api/import", json={"format": "csv", "text": "start_ms,end_ms,text\n0,100,İyi, misin?"}
        )
        assert r1.status_code == 422 and "Satır 2" in r1.json()["detail"]

        # Unquoted comma in merge -> 422 with line number
        r2 = client.post(
            "/api/merge-csv",
            json={"project": p.model_dump(), "text": "cue_id,target_text\nQA0,Merhaba, dünya"},
        )
        assert r2.status_code == 422 and "Satır 2" in r2.json()["detail"]

        # Unclosed quote -> 422 with line number
        r3 = client.post(
            "/api/import",
            json={"format": "csv", "text": 'start_ms,end_ms,text\n0,200,"Kapanmamış tırnak'},
        )
        assert r3.status_code == 422 and "Satır 2" in r3.json()["detail"]

        # Properly quoted comma + multiline Turkish text -> 200 intact
        r4 = client.post(
            "/api/import",
            json={
                "format": "csv",
                "text": 'start_ms,end_ms,text\n0,1200,"İyi, misin?\nİkinci satır"',
            },
        )
        assert r4.status_code == 200
        assert r4.json()[0]["text"] == "İyi, misin?\nİkinci satır"

        # Semicolon CSV works
        r5 = client.post(
            "/api/import",
            json={"format": "csv", "text": "start_ms;end_ms;text\n0;1200;İyi, misin?"},
        )
        assert r5.status_code == 200 and r5.json()[0]["text"] == "İyi, misin?"

        # Merge protects locked rows and returns diff preview
        r6 = client.post(
            "/api/merge-csv",
            json={
                "project": p.model_dump(),
                "text": 'cue_id,target_text\nQA0,"Merhaba, dünya"\nQA1,"Kilitli değişmemeli"',
            },
        )
        assert r6.status_code == 200
        body = r6.json()
        assert body["changed"] == ["QA0"] and body["skipped"] == ["QA1"]
        assert body["project"]["cues"][0]["text"] == "Merhaba, dünya"
        assert body["project"]["cues"][1]["text"] == "Satır 1"
        assert body["diff"][0]["cue_id"] == "QA0"


def test_ds06_and_ds07_missing_audio_and_preflight(tmp_path, tone):
    saved = takes.save(tone)["id"]
    p = make_api_project(2)
    p.session.mode = "mix"
    # Cue 0: locked candidate pointing to non-existent WAV "a"*64
    p.cues[0].candidates.append(
        Candidate(
            take_id="missing_take",
            raw="a" * 64,
            audio="a" * 64,
            render_key=session.key(p, p.cues[0]),
            round=1,
            provider="api",
            text=p.cues[0].text,
            voice="default",
        )
    )
    p.cues[0].selected = "missing_take"
    p.cues[0].locked = True
    # Cue 1: valid WAV
    p.cues[1].candidates.append(
        Candidate(
            take_id="ok_take",
            raw=saved,
            audio=saved,
            render_key=session.key(p, p.cues[1]),
            round=1,
            provider="api",
            text=p.cues[1].text,
            voice="default",
        )
    )
    p.cues[1].selected = "ok_take"

    plan_report = session.plan(p)
    assert any(
        x["cue_id"] == "QA0" and x["kind"] == "selected_audio" and x["status"] == "missing"
        for x in plan_report["asset_issues"]
    )
    # Default preflight / submit rejects before starting render
    with pytest.raises(ValueError, match="QA0"):
        session.preflight(p, plan_report)

    # Explicit opt-in allow_missing=True produces mix & reports missing cue cleanly
    out = tmp_path / "mix_out"
    report = engine.render(p, out, allow_missing=True)
    assert report["missing"] == 1
    assert report["cues"][0]["missing"] is True
    assert report["cues"][0]["missing_reason"] == "audio_missing"
    assert report["cues"][1]["file"] == "clips/00002.wav"

    # Also test stale_text detection in plan["missing_cues"] matching report["missing"]
    p2 = make_api_project(1)
    p2.session.mode = "mix"
    p2.cues[0].candidates.append(
        Candidate(
            take_id="t1",
            raw=saved,
            audio=saved,
            render_key=session.key(p2, p2.cues[0]),
            round=1,
            provider="api",
            text="Eski metin",
            voice="default",
        )
    )
    p2.cues[0].selected = "t1"
    plan2 = session.plan(p2)
    assert len(plan2["missing_cues"]) == 1
    assert plan2["missing_cues"][0]["cue_id"] == "QA0"
    assert plan2["missing_cues"][0]["kind"] == "stale_text"
    rep2 = engine.render(p2, tmp_path / "stale_mix")
    assert rep2["missing"] == len(plan2["missing_cues"]) == 1


def test_ds08_sdist_includes_tutorials_notebook_and_launchers(tmp_path):
    dist_dir = tmp_path / "dist"
    subprocess.run(
        [sys.executable, "-m", "build", "--sdist", "--outdir", str(dist_dir)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    sdist = next(dist_dir.glob("*.tar.gz"))
    forbidden = (".wav", ".onnx", ".safetensors", ".ckpt", ".pth", ".sqlite3", ".db")
    with tarfile.open(sdist) as t:
        names = t.getnames()
        assert not any(n.endswith(forbidden) for n in names), names
        extract_dir = tmp_path / "extracted"
        t.extractall(extract_dir, filter="data")
    pkg_root = next(extract_dir.iterdir())
    for rel in (
        "install.py",
        "start.sh",
        "start.bat",
        "examples/scene.csv",
        "notebooks/Dublaj-Studio-Colab.ipynb",
        "skills/dublaj-rehberi/SKILL.md",
        "skills/dublaj-rehberi/assets/ilk-sahne.csv",
        "skills/dublaj-rehberi/assets/duzeltme.csv",
        "skills/dublaj-studio/SKILL.md",
        "tests/test_distribution.py",
    ):
        assert (pkg_root / rel).is_file(), f"Missing from sdist: {rel}"
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_distribution.py"],
        cwd=pkg_root,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_ds09_openapi_contract_and_bodyless_actions(tone):
    p = make_api_project(1)
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        schema = client.get("/openapi.json").json()
        # unpack and prepare-scene document X-Studio-Upload header and multipart body
        for ep in ("/api/unpack", "/api/prepare-scene"):
            op = schema["paths"][ep]["post"]
            headers = {param["name"].lower() for param in op.get("parameters", []) if param.get("in") == "header"}
            assert "x-studio-upload" in headers, ep
            assert "multipart/form-data" in op["requestBody"]["content"], ep

        # Bodyless cancel and retry succeed (matching OpenAPI which defines no requestBody)
        res = client.post("/api/jobs", json=p.model_dump(), headers={"X-Max-Calls": "1"})
        assert res.status_code == 202
        uid = res.json()["id"]
        c_res = client.post(f"/api/jobs/{uid}/cancel")
        assert c_res.status_code == 200 and c_res.json()["state"] == "cancelled"
        # Retry still enforces X-Max-Calls
        r_fail = client.post(f"/api/jobs/{uid}/retry")
        assert r_fail.status_code == 422
        r_ok = client.post(f"/api/jobs/{uid}/retry", headers={"X-Max-Calls": "1"})
        assert r_ok.status_code == 200 and r_ok.json()["state"] == "queued"
        # Non-JSON content-type still rejected
        bad_ct = client.post(
            f"/api/jobs/{uid}/cancel", content="x=1", headers={"Content-Type": "text/plain"}
        )
        assert bad_ct.status_code == 415


def test_ds10_cli_corrupt_zip_gives_clean_turkish_error(tmp_path):
    corrupt = tmp_path / "corrupt.zip"
    corrupt.write_bytes(b"PK-no")
    out = tmp_path / "geri.json"
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    res = subprocess.run(
        [sys.executable, "-m", "dublaj", "unpack", str(corrupt), str(out)],
        capture_output=True,
        text=True,
        env=env,
    )
    assert res.returncode != 0
    assert "Traceback" not in res.stderr
    assert "bozuk" in res.stderr.lower() or "geçersiz" in res.stderr.lower()
    assert not out.exists()

    # Existing output file must not be overwritten
    existing = tmp_path / "existing.json"
    existing.write_text('{"keep": true}', encoding="utf-8")
    res2 = subprocess.run(
        [sys.executable, "-m", "dublaj", "unpack", str(corrupt), str(existing)],
        capture_output=True,
        text=True,
        env=env,
    )
    assert res2.returncode != 0
    assert "Traceback" not in res2.stderr
    assert existing.read_text(encoding="utf-8") == '{"keep": true}'

    # Valid ZIP unpacks cleanly to a new file
    p = make_api_project(1)
    pkg = tmp_path / "good.zip"
    from dublaj import portable

    portable.pack(p, pkg)
    unpacked = tmp_path / "restored.json"
    res3 = subprocess.run(
        [sys.executable, "-m", "dublaj", "unpack", str(pkg), str(unpacked)],
        capture_output=True,
        text=True,
        env=env,
    )
    assert res3.returncode == 0, res3.stderr
    assert unpacked.is_file()


def test_ds11_effective_model_resolution_and_mismatch(monkeypatch, tone):
    saved = takes.save(tone)["id"]
    p = make_api_project(3)
    p.session = Session(mode="next", metric="human", rules=[dict(after=2, low=0, below=70, count=4)])
    ratings = [69, 70, None]
    for c, rating in zip(p.cues, ratings):
        c.candidates.append(
            Candidate(
                raw=saved,
                audio=saved,
                render_key=session.key(p, c),
                round=2,
                provider="api",
                text=c.text,
                voice="default",
                rating=rating,
                recipe=session.recipe(p, c),
            )
        )
        c.selected = c.candidates[0].take_id

    # Same model (fake) -> 4, 0, 0 and effective_model="fake"
    plan_same = session.plan(p)
    assert plan_same["effective_model"] == "fake"
    assert [it["model"] for it in plan_same["items"]] == ["fake", "fake", "fake"]
    assert [it["count"] for it in plan_same["items"]] == [4, 0, 0]
    assert all(it["excluded_candidates"] == 0 for it in plan_same["items"])

    # Unset DUBLAJ_TTS_MODEL -> resolves to "default" and explains mismatch
    monkeypatch.delenv("DUBLAJ_TTS_MODEL", raising=False)
    plan_diff = session.plan(p)
    assert plan_diff["effective_model"] == "default"
    assert [it["model"] for it in plan_diff["items"]] == ["default", "default", "default"]
    assert all(it["excluded_candidates"] == 1 for it in plan_diff["items"])
    assert all("model" in it["mismatch_reasons"] for it in plan_diff["items"])
    assert all(it["previous_models"] == ["fake"] for it in plan_diff["items"])


def test_ds12_and_ds13_turkish_validation_and_import_diagnostics():
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        # DS-12: empty cues returns Turkish guidance, never raw English Pydantic text
        empty = make_api_project(1).model_dump()
        empty["cues"] = []
        r_empty = client.post("/api/validate", json=empty)
        assert r_empty.status_code == 422
        assert "List should have at least" not in r_empty.json()["detail"]
        assert "en az 1 replik" in r_empty.json()["detail"].lower()

        # DS-13: distinct diagnostics
        r_neg = client.post(
            "/api/import", json={"format": "csv", "text": "start_ms,end_ms,text\n-10,500,Merhaba"}
        )
        assert r_neg.status_code == 422 and "negatif" in r_neg.json()["detail"].lower()

        r_order = client.post(
            "/api/import", json={"format": "csv", "text": "start_ms,end_ms,text\n500,200,Merhaba"}
        )
        assert r_order.status_code == 422 and "bitiş" in r_order.json()["detail"].lower()

        r_dup = client.post(
            "/api/import",
            json={
                "format": "csv",
                "text": "cue_id,start_ms,end_ms,text\nA1,0,500,Bir\nA1,600,1200,İki",
            },
        )
        assert r_dup.status_code == 422 and "A1" in r_dup.json()["detail"]

        r_col = client.post(
            "/api/import", json={"format": "csv", "text": "start_ms,text\n0,Merhaba"}
        )
        assert r_col.status_code == 422 and "end_ms" in r_col.json()["detail"]

        rows_10001 = "start_ms,end_ms,text\n" + "\n".join(
            f"{i * 200},{i * 200 + 150},Satır {i}" for i in range(10001)
        )
        r_limit = client.post("/api/import", json={"format": "csv", "text": rows_10001})
        assert r_limit.status_code == 422
        detail = r_limit.json()["detail"]
        assert "10.000" in detail and "10001" in detail and len(detail) < 350

        rows_10000 = "start_ms,end_ms,text\n" + "\n".join(
            f"{i * 200},{i * 200 + 150},Satır {i}" for i in range(10000)
        )
        r_ok = client.post("/api/import", json={"format": "csv", "text": rows_10000})
        assert r_ok.status_code == 200 and len(r_ok.json()) == 10000


def test_ds14_installer_offline_message(capsys, tmp_path):
    catalog.menu()
    out = capsys.readouterr().out.lower()
    assert "internet" in out or "onbellek" in out

    # Run install.py offline against an isolated copy with PIP_NO_INDEX=1
    work = tmp_path / "src"
    work.mkdir()
    for name in ("install.py", "pyproject.toml", "README.md", "LICENSE"):
        (work / name).write_bytes((ROOT / name).read_bytes())
    (work / "dublaj").symlink_to(ROOT / "dublaj")
    env = {**os.environ, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    res = subprocess.run(
        [sys.executable, "install.py"],
        cwd=work,
        input="0\nH\nH\nH\n",
        text=True,
        capture_output=True,
        env=env,
    )
    assert res.returncode != 0
    assert "Traceback" not in res.stderr
    assert "kurulum tamamlanamadi" in res.stderr.lower()
    assert not (work / ".venv" / ".dublaj-installed").exists()


def test_ds17_and_skills_docs_coverage():
    sahne = (ROOT / "skills" / "dublaj-rehberi" / "references" / "sahne.md").read_text(encoding="utf-8")
    assert "Dinle ve düzenle → Kaynak ve miks → Kaynak kanalı" in sahne
    assert "Çıkış kanalı" in sahne
    assert "Kilitli" in sahne and "inceleme modunda" in sahne

    replik = (ROOT / "skills" / "dublaj-rehberi" / "references" / "replik.md").read_text(encoding="utf-8")
    assert "Kaydı miks için hazırla" in replik

    skill = (ROOT / "skills" / "dublaj-rehberi" / "SKILL.md").read_text(encoding="utf-8")
    assert "GPU" in skill and "Colab" in skill


def test_ds18_idempotency_key_dedupe_and_conflict():
    p = make_api_project(2)
    with TestClient(create_app(0), base_url="http://127.0.0.1") as client:
        key = "op-unique-001"
        r1 = client.post(
            "/api/jobs",
            json=p.model_dump(),
            headers={"X-Max-Calls": "2", "X-Idempotency-Key": key},
        )
        r2 = client.post(
            "/api/jobs",
            json=p.model_dump(),
            headers={"X-Max-Calls": "2", "X-Idempotency-Key": key},
        )
        assert r1.status_code == 202 and r2.status_code == 202
        assert r1.json()["id"] == r2.json()["id"]
        assert len(client.get("/api/jobs").json()) == 1

        # Recover job ID by idempotency key after dropped response
        found = client.get("/api/jobs", params={"idempotency_key": key}).json()
        assert len(found) == 1 and found[0]["id"] == r1.json()["id"]

        # Same key with different payload -> HTTP 409 conflict
        p_diff = p.model_copy(deep=True)
        p_diff.title = "Farklı proje"
        r_conflict = client.post(
            "/api/jobs",
            json=p_diff.model_dump(),
            headers={"X-Max-Calls": "2", "X-Idempotency-Key": key},
        )
        assert r_conflict.status_code == 409

        # New key intentionally creates a second round job
        r3 = client.post(
            "/api/jobs",
            json=p.model_dump(),
            headers={"X-Max-Calls": "2", "X-Idempotency-Key": "op-unique-002"},
        )
        assert r3.status_code == 202 and r3.json()["id"] != r1.json()["id"]

        # NEW-04: Identical payloads omitting optional project_id/cue_id share the same job_id
        minimal_payload = {
            "title": "Kimliksiz İstek",
            "provider": "api",
            "cues": [{"start": 0, "end": 600, "text": "Merhaba"}],
        }
        m1 = client.post(
            "/api/jobs",
            json=minimal_payload,
            headers={"X-Max-Calls": "1", "X-Idempotency-Key": "op-no-id-001"},
        )
        m2 = client.post(
            "/api/jobs",
            json=minimal_payload,
            headers={"X-Max-Calls": "1", "X-Idempotency-Key": "op-no-id-001"},
        )
        assert m1.status_code == 202 and m2.status_code == 202
        assert m1.json()["id"] == m2.json()["id"]


def test_new05_notebook_studio_fallback_without_venv(tmp_path):
    import runpy

    fake_root = tmp_path / "no_venv_root"
    (fake_root / "skills" / "dublaj-studio" / "scripts").mkdir(parents=True)
    for fname in ("studio.py", "notebook_studio.py"):
        (fake_root / "skills" / "dublaj-studio" / "scripts" / fname).write_bytes(
            (ROOT / "skills" / "dublaj-studio" / "scripts" / fname).read_bytes()
        )
    ns_cls = runpy.run_path(
        str(fake_root / "skills" / "dublaj-studio" / "scripts" / "notebook_studio.py")
    )["NotebookStudio"]
    adapter = ns_cls(fake_root, tmp_path / "nbhome")
    assert adapter.python.is_file()
    assert str(adapter.python) == sys.executable


def test_new11_and_new12_cli_inspect_dir_and_installer_eof(tmp_path):
    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    res = subprocess.run(
        [sys.executable, "-m", "dublaj", "studio", "--inspect", str(empty_dir)],
        capture_output=True,
        text=True,
        env=env,
    )
    assert res.returncode != 0
    assert "Traceback" not in res.stderr and "IsADirectoryError" not in res.stderr
    assert "project.json" in res.stderr

    # NEW-12: install.py handles premature EOF cleanly without raw EOFError traceback
    work = tmp_path / "eof_src"
    work.mkdir()
    for name in ("install.py", "pyproject.toml", "README.md", "LICENSE"):
        (work / name).write_bytes((ROOT / name).read_bytes())
    (work / "dublaj").symlink_to(ROOT / "dublaj")
    eof_res = subprocess.run(
        [sys.executable, "install.py"],
        cwd=work,
        input="0\n",
        text=True,
        capture_output=True,
        env={**os.environ, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"},
    )
    assert eof_res.returncode != 0
    assert "EOFError" not in eof_res.stderr and "Traceback" not in eof_res.stderr


def test_ds20_resume_blocks_model_and_target_change(monkeypatch, tone, tmp_path):
    calls = []

    def flaky_speak(p, c):
        calls.append((session.effective_model(p), c.cue_id))
        if len(calls) == 2:
            raise RuntimeError("interrupted on cue 2")
        return tone

    monkeypatch.setattr(providers, "speak", flaky_speak)
    p = make_api_project(2)
    out = tmp_path / "run1"
    with pytest.raises(RuntimeError):
        engine.render(p, out)
    assert calls == [("fake", "QA0"), ("fake", "QA1")]
    assert (out / "checkpoints" / "00000-000.json").is_file()

    # Changing model must refuse silent resume & make 0 calls
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "alternate")
    with pytest.raises(engine.BudgetError):
        engine.render(p, out)
    assert len(calls) == 2
    assert (out / "checkpoints" / "00000-000.json").is_file()

    # Changing target URL must also refuse silent resume
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "fake")
    monkeypatch.setenv("DUBLAJ_TTS_URL", "http://127.0.0.1:9999/other")
    with pytest.raises(engine.BudgetError):
        engine.render(p, out)
    assert len(calls) == 2

    # Same model & target resumes cleanly and only processes QA1
    monkeypatch.setenv("DUBLAJ_TTS_URL", "http://127.0.0.1:7070/speech")
    monkeypatch.setattr(providers, "speak", lambda proj, cue: (calls.append((session.effective_model(proj), cue.cue_id)), tone)[1])
    report = engine.render(p, out)
    assert report["missing"] == 0
    assert calls[-1] == ("fake", "QA1") and len(calls) == 3

    # Case B: raw-only checkpoint (interrupted after .raw before .json) with changed model
    out2 = tmp_path / "run2"
    out2.mkdir()
    (out2 / "checkpoints").mkdir()
    saved = takes.save(tone)["id"]
    p2 = make_api_project(1)
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "fake")
    engine._write_raw_checkpoint(
        out2 / "checkpoints" / "00000-000.raw",
        saved,
        session.key(p2, p2.cues[0]),
        "fake",
        providers.target_id("api"),
    )
    # Write matching project fingerprint so we test checkpoint model binding specifically
    excluded = {"session": {"reuse_identical"}}
    fp = hashlib.sha256(p2.model_dump_json(exclude=excluded).encode()).hexdigest()
    (out2 / "fingerprint").write_text(fp, encoding="utf-8")
    monkeypatch.setenv("DUBLAJ_TTS_MODEL", "alternate")
    with pytest.raises(engine.BudgetError):
        engine.render(p2, out2)
