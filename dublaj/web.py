"""Loopback-only Studio API."""

import base64
import hashlib
import json
import os
import re
import tempfile
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import engine, exchange, providers, queue, session, takes, vox
from .script import Project, Record, parse_srt


class Reference(Record):
    offset_ms: int = Field(ge=0, le=300000, default=0)
    length_ms: int = Field(ge=100, le=10000, default=10000)
    wav: str = Field(max_length=40000000)


class Subtitle(Record):
    format: Literal["srt", "csv"] = "srt"
    text: str = Field(max_length=12_000_000)


class Translation(Record):
    project: Project
    task: Literal["translate", "adapt", "write"] = "translate"
    target: str = Field(min_length=2, max_length=60)


class Patch(Record):
    project: Project
    text: str = Field(max_length=12_000_000)


def format_validation_error(exc: ValidationError | RequestValidationError) -> str:
    """Turn Pydantic schema errors into concise Turkish messages without leaking full input."""
    errors = exc.errors()
    if not errors:
        return "Proje alanları geçersiz."
    err = errors[0]
    loc = [x for x in err.get("loc", ()) if x != "body"]
    kind = err.get("type", "")
    msg = str(err.get("msg", ""))
    ctx = err.get("ctx") or {}
    if msg.startswith("Value error, "):
        msg = msg[len("Value error, ") :]
    if loc == ["cues"] or (len(loc) == 2 and loc[1] == "cues"):
        if kind == "too_short":
            return "Projede en az 1 replik olmalı. Önce bir replik ekleyin veya SRT/CSV içe aktarın."
        if kind == "too_long":
            limit = ctx.get("max_length", 10000)
            return f"Tek projede en fazla {limit} replik desteklenir."
    if "cues" in loc:
        pos = loc.index("cues")
        row = loc[pos + 1] + 1 if pos + 1 < len(loc) and isinstance(loc[pos + 1], int) else None
        field = loc[pos + 2] if pos + 2 < len(loc) else None
        prefix = f"Satır {row}" + (f" ({field})" if field else "") + ": " if row else ""
        if field == "start" and kind in ("greater_than_equal", "int_parsing"):
            return prefix + "Başlangıç zamanı 0 veya daha büyük bir milisaniye tamsayısı olmalı (ör. 1200)."
        if field == "end" and kind in ("greater_than", "less_than_equal", "int_parsing"):
            return prefix + "Bitiş zamanı 0'dan büyük ve en fazla 14.400.000 ms olmalı."
        if field == "text" and kind == "string_too_short":
            return prefix + "Replik metni boş olamaz."
        if field == "text" and kind == "string_too_long":
            return prefix + "Replik metni en fazla 1200 karakter olabilir."
        if field == "speaker" and kind == "string_too_short":
            return prefix + "Konuşmacı adı boş olamaz."
        if field == "cue_id":
            return prefix + "Geçersiz replik kimliği. Harf, rakam, '-' ve '_' kullanın."
        if msg:
            return prefix + msg[:240]
    if loc and loc[-1] == "title" and kind == "string_too_short":
        return "Proje adı boş olamaz."
    if kind == "missing":
        field_name = " · ".join(str(x) for x in loc) if loc else "alan"
        return f"Eksik alan: {field_name}."
    if kind == "json_invalid":
        return "Geçersiz JSON biçimi."
    field_name = " · ".join(str(x) for x in loc)
    return (f"{field_name}: {msg}" if field_name else msg)[:280]


def _remaining_remote_calls(uid: str, project: Project, plan_report: dict) -> int:
    cache = providers.home() / uid / "checkpoints"
    if not cache.is_dir():
        return int(plan_report["remote_calls"])
    remaining = 0
    for i, (c, item) in enumerate(zip(project.cues, plan_report["items"])):
        if not item["synthesis_calls"] or item["provider"] not in session.CLOUD:
            continue
        expected_key = session.key(project, c)
        for j in range(item["count"]):
            cp = cache / f"{i:05}-{j:03}.json"
            rp = cp.with_suffix(".raw")
            if cp.exists() or rp.exists():
                if cp.exists():
                    try:
                        cand = engine.Candidate.model_validate_json(cp.read_bytes())
                        if cand.render_key == expected_key:
                            continue
                    except Exception:
                        pass
                elif rp.exists():
                    continue
            remaining += 1
    return remaining


def submit(
    project,
    max_calls=0,
    allow_reference=False,
    allow_missing=False,
    idempotency_key=None,
    raw_payload=None,
):
    if idempotency_key is not None:
        idempotency_key = idempotency_key.strip()
        if not idempotency_key or len(idempotency_key) > 128 or any(c.isspace() for c in idempotency_key):
            raise ValueError("Geçersiz X-Idempotency-Key başlığı.")
    plan = session.plan(project)
    if plan["reference_calls"] and not allow_reference:
        raise ValueError("Referans ve döküm paylaşımı onayı gerekli.")
    if plan["remote_calls"] > max_calls:
        raise ValueError("API çağrı üst sınırını onaylayın.")
    session.preflight(project, plan, allow_missing=allow_missing)
    auth = session.authorization(
        project,
        plan,
        max_calls=max_calls,
        allow_reference=allow_reference,
        allow_missing=allow_missing,
    )
    req_hash = None
    if idempotency_key is not None:
        payload_for_hash = raw_payload if raw_payload is not None else project.model_dump(mode="json")
        req_hash = hashlib.sha256(
            json.dumps(
                dict(
                    project=payload_for_hash,
                    max_calls=int(max_calls),
                    allow_reference=bool(allow_reference),
                    allow_missing=bool(allow_missing),
                    routes=auth["routes"],
                ),
                sort_keys=True,
            ).encode()
        ).hexdigest()
    return queue.add(
        project,
        auth=auth,
        idempotency_key=idempotency_key,
        request_hash=req_hash,
    )


def create_app(workers=1, inspect_project=None, scene_index: Path | None = None):
    if inspect_project is not None:
        workers = 0

    @asynccontextmanager
    async def lifespan(app):
        stop = threading.Event()
        threads = [
            threading.Thread(target=queue.worker, args=(stop,), daemon=True) for _ in range(workers)
        ]
        for t in threads:
            t.start()
        try:
            yield
        finally:
            stop.set()
            for t in threads:
                t.join(1)

    app = FastAPI(title="Dublaj Studio", lifespan=lifespan, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": format_validation_error(exc)}, status_code=422)

    if scene_index is not None:
        from .scenes import Library, register

        register(app, Library.model_validate_json(scene_index.read_bytes()))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    from .studio_tools import register_tools

    register_tools(app, inspect_project is not None)
    if inspect_project is None:
        from . import portable, workspace

        workspace.register(app)
        portable.register(app)

    @app.middleware("http")
    async def local(request: Request, call_next):
        if (
            inspect_project is not None
            and request.method == "POST"
            and request.url.path
            not in {
                "/api/draft",
                "/api/plan",
                "/api/validate",
                "/api/csv",
                "/api/feedback",
                "/api/scenes/review",
                "/api/import",
                "/api/merge-csv",
                "/api/scores",
                "/api/turns",
            }
        ):
            return JSONResponse({"detail": "İnceleme modunda çalıştırma kapalı."}, 403)
        origin = request.headers.get("origin")
        if origin is not None and origin != "http://" + request.headers.get("host", ""):
            return JSONResponse({"detail": "Origin"}, 403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Origin"}, 403)
        if request.method == "POST":
            kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if request.url.path in ("/api/prepare-scene", "/api/unpack"):
                if kind != "multipart/form-data" or request.headers.get("x-studio-upload") != "1":
                    return JSONResponse(
                        {"detail": "Dosya yüklemesi ve X-Studio-Upload: 1 başlığı gerekli."}, 415
                    )
            elif re.fullmatch(r"/api/jobs/[^/]+/(cancel|retry)", request.url.path):
                length = request.headers.get("content-length")
                empty_no_ct = not kind and (length is None or length == "0")
                if not empty_no_ct and kind != "application/json":
                    return JSONResponse({"detail": "JSON gerekli"}, 415)
            elif kind != "application/json":
                return JSONResponse({"detail": "JSON gerekli"}, 415)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/docs"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    @app.get("/api/config")
    def config():
        return {
            **providers.available(),
            "workers": workers,
            "inspect": inspect_project is not None,
            "scenes": scene_index is not None,
        }

    @app.get("/api/archive")
    def archive():
        if inspect_project is None:
            raise HTTPException(404)
        return inspect_project

    @app.post("/api/scores")
    def scores(body: Patch):
        try:
            return exchange.merge_scores(body.project, body.text)
        except (KeyError, ValueError, TypeError):
            raise HTTPException(422, "cue_id, take_id, varsa sha256 ve 0–100 puanı kontrol edin.")

    @app.post("/api/import")
    def subtitle(data: Subtitle):
        try:
            cues = (exchange.read_csv if data.format == "csv" else parse_srt)(data.text)
            if not cues:
                raise ValueError("İçe aktarılacak replik bulunamadı.")
            return Project(title="Altyazı", cues=cues).cues
        except ValidationError as exc:
            raise HTTPException(422, format_validation_error(exc))
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:300])
        except Exception:
            raise HTTPException(422, "SRT / CSV biçimi okunamadı. Sütunları ve zamanları kontrol edin.")

    @app.post("/api/takes")
    def take(data: Reference):
        try:
            return takes.save(base64.b64decode(data.wav, validate=True))
        except Exception:
            raise HTTPException(422, "Kayıt okunamadı. Konuşma içeren bir dosya seçin.")

    @app.get("/api/takes/{key}")
    def listen(key: str):
        try:
            return Response(takes.read(key), media_type="audio/wav")
        except (ValueError, OSError):
            raise HTTPException(404)

    @app.get("/api/videos/{key}")
    def watch_video(key: str):
        from . import video as video_mod

        try:
            path = video_mod.find_by_key(key)
            media_type = "video/mp4" if path.suffix == ".mp4" else "video/x-matroska"
            return FileResponse(path, media_type=media_type)
        except (ValueError, OSError):
            raise HTTPException(404)

    @app.post("/api/rvc")
    def rvc(request: takes.Convert):
        try:
            return takes.convert(request)
        except Exception:
            raise HTTPException(
                422,
                "RVC dönüşümü başarısız. Applio kurulumunu, modeli ve kayıt dosyasını denetleyin.",
            )

    @app.post("/api/references")
    def reference(data: Reference):
        try:
            return vox.store(
                base64.b64decode(data.wav, validate=True), data.offset_ms, data.length_ms
            )
        except Exception:
            raise HTTPException(422, "Konuşma içeren PCM16 WAV gerekli.")

    @app.post("/api/turns")
    def turns(project: Project):
        return exchange.turns(project.cues)

    @app.post("/api/feedback")
    def feedback(project: Project):
        return Response(exchange.reviews(project), media_type="text/csv")

    @app.post("/api/csv")
    def export(project: Project):
        return Response(exchange.table(project), media_type="text/csv")

    @app.post("/api/validate")
    def validate(project: Project):
        return project

    @app.post("/api/merge-csv")
    def merge_csv(body: Patch):
        try:
            return exchange.merge_csv(body.project, body.text)
        except ValidationError as exc:
            raise HTTPException(422, format_validation_error(exc))
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:300])
        except Exception:
            raise HTTPException(422, "CSV kimlikleri, zamanlar veya metin uyuşmuyor.")

    @app.post("/api/recut")
    def recut(project: Project, marked: bool = False):
        from .cutscene import recut as slices

        try:
            return slices(project, marked)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except OSError:
            raise HTTPException(422, "Sahne kanalları bulunamadı.")

    @app.post("/api/plan")
    def plan(project: Project):
        try:
            session.validate_scene(project)
            return session.plan(project)
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/jobs/{uid}/result/project")
    def completed(uid: str):
        if info(uid)["state"] != "done":
            raise HTTPException(409)
        return Project.model_validate_json((providers.home() / uid / "project.json").read_bytes())

    draft_lock = threading.Lock()

    def _read_draft_file(path: Path):
        raw = json.loads(path.read_bytes())
        if isinstance(raw, dict) and "project" in raw and "revision" in raw:
            return Project.model_validate(raw["project"]), int(raw["revision"]), str(raw.get("tab_id", ""))
        return Project.model_validate(raw), 0, ""

    @app.post("/api/draft")
    def save_draft(
        project: Project,
        x_draft_base_revision: int | None = Header(default=None),
        x_draft_tab: str = Header(default=""),
        x_draft_force: bool = Header(default=False),
    ):
        folder = providers.home() / "drafts"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / (hashlib.sha256(project.project_id.encode()).hexdigest() + ".json")
        with draft_lock:
            current_rev = 0
            current_tab = ""
            existing = None
            if path.exists():
                existing, current_rev, current_tab = _read_draft_file(path)
                if (
                    x_draft_base_revision is not None
                    and not x_draft_force
                    and current_rev != x_draft_base_revision
                    and (not x_draft_tab or current_tab != x_draft_tab)
                ):
                    return JSONResponse(
                        {
                            "detail": "Başka bir sekme bu projeyi güncelledi.",
                            "server_revision": current_rev,
                            "server_project": existing.model_dump(mode="json"),
                        },
                        status_code=409,
                    )
            next_rev = current_rev + 1
            envelope = {
                "revision": next_rev,
                "tab_id": x_draft_tab,
                "project": project.model_dump(mode="json"),
            }
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                f.write(json.dumps(envelope).encode())
            os.replace(f.name, path)
        return {"id": project.project_id, "revision": next_rev}

    @app.get("/api/draft/{pid}")
    def load_draft(pid: str, response: Response):
        path = providers.home() / "drafts" / (hashlib.sha256(pid.encode()).hexdigest() + ".json")
        if not path.exists():
            raise HTTPException(404)
        proj, rev_no, _ = _read_draft_file(path)
        response.headers["X-Draft-Revision"] = str(rev_no)
        return proj

    @app.post("/api/translate")
    def translate(data: Translation):
        try:
            return providers.translate(data.project, data.target, data.task)
        except Exception:
            raise HTTPException(502, "Çeviri alınamadı. Bağlantıyı ve satır sayısını kontrol edin.")

    @app.post("/api/jury/preview")
    def jury_preview(body: queue.JuryJob):
        from .jury import preview

        try:
            return preview(body.project, body.options)
        except ValueError as e:
            raise HTTPException(422, str(e))
        except OSError:
            raise HTTPException(422, "Model veya kayıt klasörü okunamadı.")

    @app.post("/api/jury", status_code=202)
    def jury_submit(body: queue.JuryJob):
        if not jury_preview(body)["ready"]:
            raise HTTPException(
                422, "Eksik dosya veya uygun aday yok. Jüri ön kontrolünü yenileyin."
            )
        return {"id": queue.add(body.project, body.options)}

    @app.post("/api/jobs", status_code=202)
    async def create(
        request: Request,
        project: Project,
        x_max_calls: int = Header(default=0),
        x_allow_reference: bool = Header(default=False),
        x_allow_missing: bool = Header(default=False),
        x_idempotency_key: str | None = Header(default=None),
    ):
        raw_payload = None
        if x_idempotency_key is not None:
            try:
                raw_payload = json.loads(await request.body())
            except ValueError:
                raw_payload = None
        try:
            uid = submit(
                project,
                x_max_calls,
                x_allow_reference,
                allow_missing=x_allow_missing,
                idempotency_key=x_idempotency_key,
                raw_payload=raw_payload,
            )
            return {"id": uid}
        except queue.IdempotencyConflictError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))
        except OSError:
            raise HTTPException(422, "Kayıt bu cihazda bulunamadı.")

    @app.get("/api/jobs")
    def jobs(idempotency_key: str | None = None):
        if idempotency_key is not None:
            uid = queue.lookup_idempotency(idempotency_key.strip())
            return queue.listing(uid) if uid else []
        return queue.listing()

    @app.get("/api/jobs/{uid}")
    def info(uid: str):
        row = queue.listing(uid)
        if not row:
            raise HTTPException(404)
        return row[0]

    @app.post("/api/jobs/{uid}/{action}")
    def change(
        uid: str,
        action: Literal["cancel", "retry"],
        x_max_calls: int = Header(default=0),
        x_allow_reference: bool = Header(default=False),
        x_allow_missing: bool = Header(default=False),
    ):
        auth = None
        additional_calls = None
        if action == "retry" and info(uid)["phase"] is None:
            p = queue.project(uid)
            plan_report = session.plan(p)
            folder = providers.home() / uid
            try:
                engine._check_runtime(folder, p, plan_report, folder / "checkpoints")
            except engine.BudgetError as e:
                raise HTTPException(422, str(e))
            if plan_report["reference_calls"] and not x_allow_reference:
                raise HTTPException(422, "Referans ve döküm paylaşımı onayı gerekli.")
            required = _remaining_remote_calls(uid, p, plan_report)
            if required > x_max_calls:
                raise HTTPException(422, "API çağrı üst sınırını yeniden onaylayın.")
            try:
                session.preflight(p, plan_report, allow_missing=x_allow_missing)
            except ValueError as e:
                raise HTTPException(422, str(e))
            auth = session.authorization(
                p,
                plan_report,
                max_calls=x_max_calls,
                allow_reference=x_allow_reference,
                allow_missing=x_allow_missing,
            )
            additional_calls = x_max_calls
        if not queue.change(uid, action, auth=auth, additional_calls=additional_calls):
            raise HTTPException(409, "İşin durumu değişti.")
        return info(uid)

    @app.get("/api/jobs/{uid}/project")
    def project(uid: str):
        info(uid)
        return queue.project(uid)

    @app.get("/api/jobs/{uid}/{file}")
    def artifact(
        uid: str,
        file: Literal[
            "report.json", "mix.wav", "bundle.zip", "dialogue.srt", "dubbed.mp4", "dubbed.mkv"
        ],
    ):
        if info(uid)["state"] != "done":
            raise HTTPException(409)
        path = providers.home() / uid / file
        if not path.is_file():
            raise HTTPException(404)
        inline = file in ("mix.wav", "dubbed.mp4", "dubbed.mkv")
        media_type = (
            "video/mp4"
            if file == "dubbed.mp4"
            else "video/x-matroska"
            if file == "dubbed.mkv"
            else None
        )
        return FileResponse(path, filename=None if inline else file, media_type=media_type)

    app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
    return app
