"""Resume interrupted jobs one candidate at a time. Originals are immutable."""

import hashlib
import json
import os
import zipfile
from pathlib import Path

from . import providers, session, sound, takes
from .exchange import table
from .script import Candidate, Project, as_srt


class Cancelled(Exception):
    pass


class BudgetError(ValueError):
    """Raised when execution violates the approved model, target, or API call budget."""


def atomic(path, content):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def _read_raw_checkpoint(rawpath, expected_key, expected_model, expected_target):
    text = rawpath.read_text(encoding="utf-8").strip()
    if text.startswith("{"):
        meta = json.loads(text)
        if (
            meta.get("render_key") != expected_key
            or meta.get("model") != expected_model
            or meta.get("target") != expected_target
        ):
            raise BudgetError(
                "Ham ses ara kaydı farklı model veya hizmet adresiyle üretilmiş. Yeni çıktı klasörü kullanın."
            )
        return meta["raw"]
    # Legacy plain-digest .raw file has no model/target binding; only allow if verified by runtime.json.
    return text


def _write_raw_checkpoint(rawpath, raw, render_key, model, target):
    atomic(
        rawpath,
        json.dumps(
            dict(raw=raw, render_key=render_key, model=model, target=target),
            sort_keys=True,
        ),
    )


def _verify_auth(p, plan, auth, require_auth):
    if auth is None:
        if require_auth and (plan["remote_calls"] > 0 or plan["reference_calls"] > 0):
            raise BudgetError(
                "Bu ücretli işin izin kaydı bulunmuyor. Yeni plan oluşturup tekrar onaylayın."
            )
        return
    if auth.get("provider") != p.provider:
        raise BudgetError("Üretim motoru değişti. Yeni plan ve onay gerekli.")
    current_routes = session.execution_context(p, plan)
    approved_routes = auth.get("routes") or {}
    for prov, info in current_routes.items():
        if prov in approved_routes and approved_routes[prov] != info:
            raise BudgetError(
                "Model veya hizmet adresi değişti. Yeni onay olmadan üretim yapılamaz."
            )
    allowed_cues = auth.get("allowed_cues") or {}
    for c, item in zip(p.cues, plan["items"]):
        if not item["count"]:
            continue
        allowed = allowed_cues.get(c.cue_id)
        if not allowed:
            raise BudgetError(
                "Plan değişti; onaylanmamış replik üretimi engellendi. Yeni plan ve onay gerekli."
            )
        target = providers.target_id(item["provider"])
        if (
            item["count"] > allowed["count"]
            or item["provider"] != allowed["provider"]
            or item["model"] != allowed["model"]
            or target != allowed["target"]
            or session.key(p, c) != allowed["render_key"]
        ):
            raise BudgetError(
                "Model, hedef adres veya üretim ayarları değişti. Yeni plan ve onay gerekli."
            )
        if item["sends_reference"] and not auth.get("allow_reference"):
            raise BudgetError("Referans ve döküm paylaşımı onayı gerekli.")


def _check_runtime(folder, p, plan, cache):
    current_routes = session.execution_context(p, plan)
    runtime_path = folder / "runtime.json"
    if runtime_path.exists():
        stored = json.loads(runtime_path.read_text(encoding="utf-8"))
        if stored.get("routes") != current_routes or stored.get("provider") != p.provider:
            raise BudgetError(
                "Model veya hizmet adresi değişti; önceki ara kayıtlarla devam edilemez. Yeni çıktı klasörü kullanın."
            )
        return None
    if cache.exists() and any(cache.iterdir()):
        # Legacy checkpoints without runtime.json: verify any existing checkpoint matches current render_key/model.
        for cp in sorted(cache.glob("*.json")):
            a = Candidate.model_validate_json(cp.read_bytes())
            idx = int(cp.stem.split("-")[0])
            if idx < len(p.cues):
                c = p.cues[idx]
                routed, _ = session.route(p, c)
                if a.render_key != session.key(p, c) or (
                    isinstance(a.recipe, dict)
                    and a.recipe.get("model")
                    and a.recipe.get("model") != session.effective_model(routed)
                ):
                    raise BudgetError(
                        "Önceki ara kayıtlar farklı model veya ayarlarla üretilmiş. Yeni çıktı klasörü kullanın."
                    )
        for rp in sorted(cache.glob("*.raw")):
            text = rp.read_text(encoding="utf-8").strip()
            if not text.startswith("{") and any(
                item["provider"] in session.CLOUD for item in plan["items"]
            ):
                raise BudgetError(
                    "Model bilgisi eksik ham ara kayıt bulundu. Güvenlik için yeni çıktı klasörü kullanın."
                )
    return dict(version=1, provider=p.provider, routes=current_routes)


def generate(p, c, item, cache, progress, n, *, auth=None, reserve_call=None):
    fresh = []
    routed, _ = session.route(p, c)
    expected_key = session.key(p, c)
    expected_model = "recording" if c.take else session.effective_model(routed)
    expected_target = providers.target_id("recording" if c.take else routed.provider)
    for j in range(item["count"]):
        if not progress(n):
            raise Cancelled()
        path = cache / f"{n:05}-{j:03}.json"
        if path.exists():
            a = Candidate.model_validate_json(path.read_bytes())
            if a.render_key != expected_key or (
                not c.take
                and isinstance(a.recipe, dict)
                and a.recipe.get("model")
                and a.recipe.get("model") != expected_model
            ):
                raise BudgetError(
                    "Ara kayıt farklı model veya ayarlarla üretilmiş. Yeni çıktı klasörü kullanın."
                )
            takes.read(a.raw)
            takes.read(a.audio)
        else:
            rawpath = path.with_suffix(".raw")
            if rawpath.exists():
                raw = _read_raw_checkpoint(rawpath, expected_key, expected_model, expected_target)
                takes.read(raw)
            elif item.get("reuse_from") is not None:
                # Missing or damaged checkpoints must never trigger extra paid calls.
                original = cache / f"{item['reuse_from']:05}-{j:03}.json"
                candidate = Candidate.model_validate_json(original.read_bytes())
                if candidate.render_key != expected_key:
                    raise ValueError("Ham kayıt üretim ayarları uyuşmuyor")
                raw = candidate.raw
                takes.read(raw)
                _write_raw_checkpoint(rawpath, raw, expected_key, expected_model, expected_target)
            else:
                if c.take:
                    raw = c.take
                else:
                    if routed.provider in session.CLOUD:
                        if session.reference_enabled(routed) and auth and not auth.get("allow_reference"):
                            raise BudgetError("Referans ve döküm paylaşımı onayı gerekli.")
                        if reserve_call is not None:
                            reserve_call()
                    raw = takes.save(providers.speak(*session.route(p, c)))["id"]
                _write_raw_checkpoint(rawpath, raw, expected_key, expected_model, expected_target)
            a = session.build(p, c, raw, item["round"])
            atomic(path, a.model_dump_json())
        fresh.append(a)
    return session.choose(p, c, fresh)


def render(
    project: Project,
    folder: Path,
    progress=lambda n: True,
    *,
    auth=None,
    reserve_call=None,
    require_auth=False,
    allow_missing=False,
):
    from .runtime import provider_session

    session.validate_scene(project)
    folder.mkdir(exist_ok=True, parents=True)
    # Preserve fingerprints of interrupted projects created before reuse was introduced.
    excluded = None if project.session.reuse_identical else {"session": {"reuse_identical"}}
    key = hashlib.sha256(project.model_dump_json(exclude=excluded).encode()).hexdigest()
    marker = folder / "fingerprint"
    if marker.exists() and marker.read_text() != key:
        raise ValueError("Use a fresh directory for a changed project")
    if not marker.exists() and any(folder.iterdir()):
        raise ValueError("Use an empty output directory")
    p = project.model_copy(deep=True)
    plan = session.plan(p)
    _verify_auth(p, plan, auth, require_auth)
    cache = folder / "checkpoints"
    new_runtime = _check_runtime(folder, p, plan, cache)
    allow_missing = bool(allow_missing or (auth and auth.get("allow_missing")))
    session.preflight(p, plan, allow_missing=allow_missing)
    atomic(marker, key)
    if new_runtime is not None:
        atomic(folder / "runtime.json", json.dumps(new_runtime, sort_keys=True))
    cache.mkdir(exist_ok=True)
    (folder / "clips").mkdir(exist_ok=True)
    log = []
    last = 0
    with provider_session():
        for i, (c, item) in enumerate(zip(p.cues, plan["items"])):
            if not progress(i):
                raise Cancelled()
            if p.scene_mix and c.mix_mode != "dub":
                if c.mix_mode == "original":
                    missing_src = False
                    if not c.source:
                        missing_src = True
                    else:
                        try:
                            takes.read(c.source)
                        except (OSError, ValueError):
                            if not allow_missing:
                                raise
                            missing_src = True
                    if missing_src:
                        log.append(
                            dict(
                                index=i + 1,
                                start_ms=c.start,
                                cue_id=c.cue_id,
                                file=None,
                                duration_ms=0,
                                review=True,
                                missing=True,
                                missing_reason="source_missing",
                            )
                        )
                        continue
                log.append(
                    dict(
                        index=i + 1,
                        start_ms=c.start,
                        cue_id=c.cue_id,
                        file=None,
                        duration_ms=c.end - c.start if c.mix_mode == "original" else 0,
                        review=False,
                        missing=False,
                    )
                )
                continue
            a = generate(p, c, item, cache, progress, i, auth=auth, reserve_call=reserve_call)
            path = folder / f"clips/{i + 1:05}.wav"
            if not a or a.rejected or a.text != c.text:
                log.append(
                    dict(
                        index=i + 1,
                        start_ms=c.start,
                        cue_id=c.cue_id,
                        file=None,
                        duration_ms=0,
                        review=True,
                        missing=True,
                        missing_reason=(
                            "stale_text"
                            if a and a.text != c.text
                            else "rejected"
                            if a and a.rejected
                            else "unselected"
                        ),
                    )
                )
                continue
            # Speed limits and placement may change without another synthesis call.
            speed = c.max_speed or p.max_speed
            try:
                if not c.locked and (
                    a.stats.get("source") != c.source
                    or a.stats.get("window_ms") != c.end - c.start
                    or a.stats.get("max_speed") != speed
                ):
                    a.audio, a.stats, a.technical = session.assess(c, takes.read(a.raw), speed)
                audio = takes.read(a.audio)
            except (OSError, ValueError):
                if not allow_missing:
                    raise
                log.append(
                    dict(
                        index=i + 1,
                        start_ms=c.start,
                        cue_id=c.cue_id,
                        take_id=a.take_id,
                        file=None,
                        duration_ms=0,
                        review=True,
                        missing=True,
                        missing_reason="audio_missing",
                    )
                )
                continue
            stats = {
                k: v
                for k, v in a.stats.items()
                if k
                in {
                    "window_ms",
                    "duration_ms",
                    "start_delta_ms",
                    "end_delta_ms",
                    "trim_ms",
                    "speed",
                    "deviation_ms",
                    "max_speed",
                }
            }
            # A reviewed archive clip can be locked before it has any fit measurements.
            # Measure it only during an explicit mix, without altering the approved audio.
            if c.locked and not {
                "window_ms",
                "start_delta_ms",
                "end_delta_ms",
                "duration_ms",
                "deviation_ms",
            }.issubset(stats):
                y = sound.decode(audio)
                lo, hi = sound.bounds(y)
                slot = c.end - c.start
                start = round(lo / sound.MS)
                end = round(hi / sound.MS) - slot
                stats.update(
                    window_ms=slot,
                    duration_ms=round(len(y) / sound.MS),
                    start_delta_ms=start,
                    end_delta_ms=end,
                    deviation_ms=max(abs(start), abs(end)),
                )
            if stats.get("window_ms") != c.end - c.start:
                stats["end_delta_ms"] += stats["window_ms"] - (c.end - c.start)
                stats["window_ms"] = c.end - c.start
                stats["deviation_ms"] = max(
                    abs(stats["end_delta_ms"]), abs(stats["start_delta_ms"])
                )
            stats.update(session.source_metrics(c, stats))
            a.stats.update(stats)
            overlap = max(0, last - c.start)
            stats["overlap_ms"] = overlap
            a.stats["overlap_ms"] = overlap
            stats["review"] = bool(
                overlap
                or stats["deviation_ms"] > 100
                or stats["confidence"] == "low"
                or max(
                    abs(stats.get(k) or 0) for k in ["source_start_delta_ms", "source_end_delta_ms"]
                )
                >= 300
            )
            stats["priority"] = (
                "high"
                if stats["deviation_ms"] >= 500
                else "check"
                if stats["deviation_ms"] >= 300
                else "normal"
            )
            row = dict(
                index=i + 1,
                start_ms=c.start,
                cue_id=c.cue_id,
                take_id=a.take_id,
                file=path.relative_to(folder).as_posix(),
                sha256=a.audio,
                **stats,
            )
            path.write_bytes(audio)
            last = max(last, c.start + stats["duration_ms"])
            log.append(row)
    if not progress(len(log)):
        raise Cancelled()
    scene = None
    if p.scene_mix:
        from .scene_mix import mix

        scene = mix(p, folder, log, allow_missing=allow_missing)
        clipped = 0
    else:
        clipped = sound.mix(p, folder, log)
    report = dict(
        clipped_samples=clipped,
        review=sum(r["review"] for r in log),
        missing=sum(bool(r.get("missing")) for r in log),
        scene=scene,
        generated=plan["total"],
        reused=plan["reused"],
        planned_synthesis_calls=plan["synthesis_calls"],
        cues=log,
    )
    p.session.mode = "fill"
    p.session.common_note = ""
    atomic(folder / "report.json", json.dumps(report, indent=2))
    atomic(folder / "project.json", p.model_dump_json(indent=2))
    atomic(folder / "dialogue.srt", as_srt(p))
    atomic(folder / "dialogue.csv", table(p))
    with zipfile.ZipFile(folder / "bundle.tmp", "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for file in ["mix.wav", "dialogue.srt", "dialogue.csv", "report.json"] + [
            r["file"] for r in log if r["file"]
        ]:
            z.write(folder / file, file)
        if scene:
            for file in scene["channel_files"]:
                z.write(folder / file, file)
    os.replace(folder / "bundle.tmp", folder / "bundle.zip")
    return report
