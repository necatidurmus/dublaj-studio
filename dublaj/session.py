"""Shared planning rules. A round is planned before any provider is called."""

import hashlib
import json
import os
import re

from . import sound, takes
from .script import Candidate

CLOUD = {"api", "openrouter", "fish", "elevenlabs"}


def intensity(c):
    if c.intensity != "auto":
        return c.intensity
    # Read direction metadata only. Never guess from words in the spoken script.
    tokens = set(re.findall(r"[^\W_]+", c.style.casefold().replace("i\u0307", "i")))
    if tokens & {
        "intense",
        "furious",
        "shouting",
        "angry",
        "angrily",
        "excited",
        "screaming",
        "yelling",
        "sobbing",
        "pain",
        "rage",
        "panic",
        "yoğun",
        "ağır",
        "öfke",
        "öfkeli",
        "acı",
        "çığlık",
        "bağırma",
        "bağırarak",
        "panik",
        "heyecanlı",
        "ağlıyor",
    }:
        return "intense"
    if tokens & {
        "calm",
        "calmly",
        "relaxed",
        "quiet",
        "soft",
        "neutral",
        "gentle",
        "steady",
        "sakin",
        "rahat",
        "yumuşak",
        "nötr",
        "dingin",
    }:
        return "calm"
    return "unknown"


def route(p, c):
    if p.provider != "hybrid":
        return p, c
    if c.take or intensity(c) != "calm":
        return p.model_copy(update=dict(provider="vox", model="", s3_prompt=False)), c
    use_prompt = p.s3_prompt and p.s3_gateway == "openrouter"
    voice = (c.voice or p.voice) if use_prompt else (c.s3_voice or p.s3_voice or "default")
    line = c.model_copy(update=dict(voice=voice))
    return p.model_copy(
        update=dict(provider=p.s3_gateway, model=p.s3_model, s3_prompt=use_prompt, tagged=False)
    ), line


def reference_enabled(p):
    return p.provider == "openrouter" and p.s3_prompt


def effective_model(p):
    if p.provider == "api":
        return p.model or os.getenv("DUBLAJ_TTS_MODEL") or "default"
    return p.model or p.provider


def recipe(p, c):
    p, c = route(p, c)
    voice = c.voice or p.voice
    profile = p.profiles.get(voice)
    if c.take:
        return {"take": c.take, "text": c.text}
    return dict(
        steps=c.steps if p.provider == "vox" else None,
        cfg=c.cfg if p.provider == "vox" else None,
        provider=p.provider,
        model=effective_model(p),
        voice=voice,
        text=c.text,
        style=c.style if p.tagged and p.provider == "vox" else "",
        profile=profile.model_dump()
        if profile and p.provider == "vox"
        else (
            dict(prompt=profile.prompt, transcript=profile.transcript)
            if profile and reference_enabled(p)
            else None
        ),
    )


def key(p, c):
    return hashlib.sha256(json.dumps(recipe(p, c), sort_keys=True).encode()).hexdigest()


def execution_context(p, report=None):
    from . import providers

    report = report or plan(p)
    routes = {}
    for c, item in zip(p.cues, report["items"]):
        routed, _ = route(p, c)
        prov = item["provider"]
        if prov not in routes:
            routes[prov] = dict(
                model="recording" if prov == "recording" else effective_model(routed),
                target=providers.target_id(prov),
            )
    return routes


def authorization(p, report, max_calls, allow_reference, allow_missing=False):
    from . import providers

    allowed_cues = {}
    for c, item in zip(p.cues, report["items"]):
        if item["count"] > 0:
            allowed_cues[c.cue_id] = dict(
                count=int(item["count"]),
                synthesis_calls=int(item["synthesis_calls"]),
                provider=item["provider"],
                model=item["model"],
                target=providers.target_id(item["provider"]),
                sends_reference=bool(item["sends_reference"]),
                render_key=key(p, c),
            )
    return dict(
        version=1,
        provider=p.provider,
        routes=execution_context(p, report),
        max_calls=int(max_calls),
        allow_reference=bool(allow_reference),
        allow_missing=bool(allow_missing),
        planned_remote_calls=int(report["remote_calls"]),
        planned_reference_calls=int(report["reference_calls"]),
        allowed_cues=allowed_cues,
    )


def _check_digest(kind, digest, cache, verify=True):
    from . import providers

    tag = (kind, digest, verify)
    if tag in cache:
        return cache[tag]
    folder = "references" if kind in ("reference", "prompt") else "takes"
    path = providers.home() / folder / f"{digest}.wav"
    issue = None
    if not path.is_file():
        issue = "missing"
    elif verify:
        try:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                issue = "damaged"
            else:
                sound.decode(data)
        except (OSError, ValueError):
            issue = "damaged"
    cache[tag] = issue
    return issue


def audit_assets(p, report=None, *, verify=False):
    """Inspect missing selections and missing/damaged audio files without stopping on first error."""
    issues = []
    missing_cues = []
    cache = {}
    items = report["items"] if report is not None else [dict(count=0)] * len(p.cues)
    if p.scene_mix:
        if p.scene_mix.video is not None:
            from . import video as video_mod

            try:
                video_mod.verify(p.scene_mix.video, check_hash=verify)
            except FileNotFoundError:
                issues.append(
                    dict(
                        kind="scene_video",
                        key=p.scene_mix.video.sha256,
                        status="missing",
                        blocking=False,
                        detail="Video kaynağı bu cihazda bulunamadı (eksik onayıyla yalnız ses miksi alınabilir).",
                    )
                )
            except ValueError:
                issues.append(
                    dict(
                        kind="scene_video",
                        key=p.scene_mix.video.sha256,
                        status="damaged",
                        blocking=False,
                        detail="Video kaynağı bozulmuş (eksik onayıyla yalnız ses miksi alınabilir).",
                    )
                )
        for ch_kind, ch_name, digest in [
            ("scene_speech", p.scene_mix.dominant, p.scene_mix.speech),
            *[
                (f"scene_{part}", t.name, getattr(t, part))
                for t in p.scene_mix.tracks
                for part in ("speech", "music", "effects")
            ],
        ]:
            status = _check_digest("take", digest, cache, verify=verify)
            if status:
                issues.append(
                    dict(
                        kind=ch_kind,
                        channel=ch_name,
                        key=digest,
                        status=status,
                        blocking=True,
                        detail=f"Sahne kanalı ({ch_name} · {ch_kind}) dosyası {'eksik' if status == 'missing' else 'bozuk'}.",
                    )
                )
    for idx, (c, item) in enumerate(zip(p.cues, items), 1):
        routed, line = route(p, c)
        will_generate = bool(item.get("count"))
        if p.scene_mix and c.mix_mode == "mute":
            continue
        if p.scene_mix and c.mix_mode == "original":
            if not c.source:
                missing_cues.append(
                    dict(cue_id=c.cue_id, index=idx, kind="unselected", detail="Özgün ses bağlantısı yok.")
                )
                issues.append(
                    dict(
                        cue_id=c.cue_id,
                        index=idx,
                        kind="source",
                        key=None,
                        status="missing",
                        blocking=False,
                        detail=f"#{idx} ({c.cue_id}): Özgün konuşma kaynağı eksik.",
                    )
                )
            else:
                status = _check_digest("take", c.source, cache, verify=verify)
                if status:
                    issues.append(
                        dict(
                            cue_id=c.cue_id,
                            index=idx,
                            kind="source",
                            key=c.source,
                            status=status,
                            blocking=False,
                            detail=f"#{idx} ({c.cue_id}): Özgün ses dosyası {'eksik' if status == 'missing' else 'bozuk'}.",
                        )
                    )
            continue
        if will_generate:
            if c.take:
                status = _check_digest("take", c.take, cache, verify=verify)
                if status:
                    issues.append(
                        dict(
                            cue_id=c.cue_id,
                            index=idx,
                            kind="take",
                            key=c.take,
                            status=status,
                            blocking=True,
                            detail=f"#{idx} ({c.cue_id}): Ham kayıt dosyası {'eksik' if status == 'missing' else 'bozuk'}.",
                        )
                    )
            elif routed.provider == "vox" or reference_enabled(routed):
                voice = line.voice or routed.voice
                profile = routed.profiles.get(voice)
                if profile:
                    if routed.provider == "vox" and profile.mode in ("voice", "both") and profile.reference:
                        status = _check_digest("reference", profile.reference, cache, verify=verify)
                        if status:
                            issues.append(
                                dict(
                                    cue_id=c.cue_id,
                                    index=idx,
                                    kind="reference",
                                    profile=voice,
                                    key=profile.reference,
                                    status=status,
                                    blocking=True,
                                    detail=f"#{idx} ({c.cue_id}): '{voice}' ses referansı {'eksik' if status == 'missing' else 'bozuk'}.",
                                )
                            )
                    if (
                        (routed.provider == "vox" and profile.mode in ("prompt", "both"))
                        or reference_enabled(routed)
                    ) and profile.prompt:
                        status = _check_digest("prompt", profile.prompt, cache, verify=verify)
                        if status:
                            issues.append(
                                dict(
                                    cue_id=c.cue_id,
                                    index=idx,
                                    kind="prompt",
                                    profile=voice,
                                    key=profile.prompt,
                                    status=status,
                                    blocking=True,
                                    detail=f"#{idx} ({c.cue_id}): '{voice}' örnek ses dosyası {'eksik' if status == 'missing' else 'bozuk'}.",
                                )
                            )
            continue
        active = c.current()
        if not active or active.rejected or active.text != c.text:
            kind = (
                "stale_text"
                if active and active.text != c.text
                else "rejected"
                if active and active.rejected
                else "unselected"
            )
            missing_cues.append(
                dict(
                    cue_id=c.cue_id,
                    index=idx,
                    kind=kind,
                    detail=(
                        "Metin değiştiği için seçili aday geçersiz."
                        if kind == "stale_text"
                        else "Seçili aday reddedilmiş."
                        if kind == "rejected"
                        else "Mikste kullanılacak aday seçilmemiş."
                    ),
                )
            )
            continue
        status = _check_digest("take", active.audio, cache, verify=verify)
        if status:
            issues.append(
                dict(
                    cue_id=c.cue_id,
                    index=idx,
                    kind="selected_audio",
                    take_id=active.take_id,
                    key=active.audio,
                    locked=c.locked,
                    status=status,
                    blocking=False,
                    detail=f"#{idx} ({c.cue_id}): Seçili WAV dosyası {'bulunamadı' if status == 'missing' else 'bozuk'}.",
                )
            )
        speed = c.max_speed or p.max_speed
        needs_refit = not c.locked and (
            active.stats.get("source") != c.source
            or active.stats.get("window_ms") != c.end - c.start
            or active.stats.get("max_speed") != speed
        )
        if needs_refit:
            raw_status = _check_digest("take", active.raw, cache, verify=verify)
            if raw_status:
                issues.append(
                    dict(
                        cue_id=c.cue_id,
                        index=idx,
                        kind="raw_audio",
                        take_id=active.take_id,
                        key=active.raw,
                        locked=c.locked,
                        status=raw_status,
                        blocking=False,
                        detail=f"#{idx} ({c.cue_id}): Yeniden zamanlama için ham ses dosyası {'bulunamadı' if raw_status == 'missing' else 'bozuk'}.",
                    )
                )
        if c.source:
            src_status = _check_digest("take", c.source, cache, verify=verify)
            if src_status:
                issues.append(
                    dict(
                        cue_id=c.cue_id,
                        index=idx,
                        kind="source",
                        key=c.source,
                        locked=c.locked,
                        status=src_status,
                        blocking=False,
                        detail=f"#{idx} ({c.cue_id}): Özgün kaynak ses dosyası {'bulunamadı' if src_status == 'missing' else 'bozuk'}.",
                    )
                )
    return dict(missing_cues=missing_cues, asset_issues=issues)


def jury_context(c):
    return (c.source_text, c.intensity, c.style, c.text)


def score(a, metric, cue=None):
    if metric == "jury":
        j = a.jury
        if (
            j
            and cue
            and j.status == "puanlandı"
            and j.audio == a.audio
            and (j.source, j.start, j.end, j.speaker, j.context)
            == (cue.source, cue.start, cue.end, cue.speaker, jury_context(cue))
        ):
            return j.rank_score
        return None
    return getattr(a, {"technical": "technical", "human": "rating", "model": "model_score"}[metric])


def plan(p):
    s = p.session
    items = []
    remote = reference_calls = remote_chars = chars = bytes_ = 0
    routes = {}
    first = {}
    reused = 0
    for c in p.cues:
        active = c.current()
        fingerprint = key(p, c)
        candidates = [a for a in c.candidates if a.render_key == fingerprint]
        last = max((a.round for a in candidates), default=0)
        count = 0
        reason = "reuse"
        best = None
        if c.locked:
            reason = "locked"
        elif p.scene_mix and c.mix_mode != "dub":
            reason = c.mix_mode
        elif s.mode == "mix":
            reason = "mix"
        elif s.mode == "marked" and not c.marked:
            reason = "reuse"
        elif c.take:
            if not active or active.raw != c.take or active.text != c.text:
                count = 1
                reason = "recording"
            else:
                reason = "recording"
        elif s.mode == "marked":
            count = c.count or s.initial
            reason = "manual"
        elif s.mode == "fill":
            if not active or active.render_key != fingerprint or active.rejected:
                count = c.count or s.initial
                reason = "fill"
        elif s.mode == "next":
            scores = [
                score(a, s.metric, c)
                for a in candidates
                if not a.rejected and score(a, s.metric, c) is not None
            ]
            if not candidates:
                count = c.count or s.initial
                reason = "initial"
            elif not scores:
                reason = "unscored"
            else:
                best = max(scores)
                if best >= s.accept:
                    reason = "accepted"
                else:
                    count = next(
                        (r.count for r in s.rules if r.after == last and r.low <= best < r.below), 0
                    )
                    reason = "rule" if count else "review"
        remaining = min(200 - len(c.candidates), s.cap - len(candidates))
        if count > remaining and count:
            count = max(0, remaining)
            reason = "limit"
        # Share the nth raw take only within a fresh, explicitly opted-in fill.
        # Never reuse manual retries or transfer fit measurements across windows.
        origin = None
        if (
            s.reuse_identical
            and count
            and reason == "fill"
            and not c.take
            and not c.candidates
            and not c.direction
            and not c.marked
            and not c.parent_id
        ):
            group = (fingerprint, c.speaker, c.intensity, c.style, count)
            if group in first:
                origin = first[group]
                reused += count
            else:
                first[group] = len(items)
        calls = count if origin is None and not c.take else 0
        chars += calls * len(c.text)
        bytes_ += calls * len(c.text.encode())
        routed, line = route(p, c)
        provider = "recording" if c.take else routed.provider
        model = "recording" if c.take else effective_model(routed)
        excluded = [a for a in c.candidates if a.render_key != fingerprint]
        prev_models = sorted(
            {
                str(a.recipe.get("model"))
                for a in excluded
                if isinstance(a.recipe, dict) and a.recipe.get("model")
            }
        )
        mismatch_reasons = []
        if excluded:
            if any(a.text != c.text for a in excluded):
                mismatch_reasons.append("text")
            if any(a.provider != provider for a in excluded):
                mismatch_reasons.append("provider")
            if any(m != model for m in prev_models):
                mismatch_reasons.append("model")
            if not mismatch_reasons:
                mismatch_reasons.append("settings")
        if count:
            routes[provider] = routes.get(provider, 0) + count
            if provider in CLOUD:
                remote += calls
                remote_chars += calls * len(c.text)
                if reference_enabled(routed):
                    reference_calls += calls
        items.append(
            dict(
                cue_id=c.cue_id,
                count=count,
                reuse_from=origin,
                synthesis_calls=calls,
                round=last + 1,
                reason=reason,
                score=best,
                provider=provider,
                voice=line.voice or routed.voice,
                model=model,
                intensity=intensity(c),
                sends_reference=not c.take and reference_enabled(routed),
                excluded_candidates=len(excluded),
                previous_models=prev_models,
                mismatch_reasons=mismatch_reasons,
            )
        )
    total = sum(i["count"] for i in items)
    if total > s.total_cap:
        raise ValueError("Oturumun aday sınırı aşıldı.")

    report = dict(
        provider=p.provider,
        effective_model=effective_model(p),
        items=items,
        total=total,
        reused=reused,
        synthesis_calls=sum(i["synthesis_calls"] for i in items),
        characters=chars,
        utf8_bytes=bytes_,
        remote_calls=remote,
        reference_calls=reference_calls,
        remote_characters=remote_chars,
        routes=routes,
        estimated_cost=None if remote else 0,
    )
    audit = audit_assets(p, report, verify=False)
    report["missing_cues"] = audit["missing_cues"]
    report["asset_issues"] = audit["asset_issues"]
    return report


def validate_scene(p, marked=False):
    if not p.scene_mix:
        return
    for i, c in enumerate(p.cues, 1):
        if c.mix_mode == "mute" or (marked and not c.marked):
            continue
        expected = c.source_channel or p.scene_mix.channel or c.detected_channel
        if c.locked and c.mix_mode == "dub":
            continue
        if not c.source or (
            not c.locked and (c.cut_span != (c.start, c.end) or c.cut_channel != expected)
        ):
            raise ValueError(f"#{i} için güncel zaman ve kanalla önce kaynakları yeniden kes.")


def preflight(p, report, allow_missing=False):
    validate_scene(p)
    from . import providers, vox

    audit = audit_assets(p, report, verify=True)
    issues = audit["asset_issues"]
    blocking = [x for x in issues if x["blocking"] or not allow_missing]
    if blocking:
        summary = " ".join(x["detail"] for x in blocking[:5])
        if len(blocking) > 5:
            summary += f" (+{len(blocking) - 5} diğer eksik/bozuk dosya)"
        raise ValueError("Eksik veya bozuk ses dosyaları var: " + summary)

    cfg = providers.available()
    original = p
    for cue, item in zip(original.cues, report["items"]):
        p, c = route(original, cue)
        if not item["count"]:
            continue
        if c.take:
            takes.read(c.take)
            continue
        if p.provider == "vox":
            if not cfg["vox"]:
                raise ValueError("VoxCPM2 bulunamadı. Kurulumdan seçin.")
            vox.options(p, c)
        if p.provider == "piper" and (c.voice or p.voice) not in cfg["piper"]:
            raise ValueError("Piper sesi eksik.")
        if p.provider in CLOUD:
            if not cfg[p.provider]:
                raise ValueError("Seçilen ses API’si yapılandırılmamış.")
            if reference_enabled(p):
                providers.prompt_audio(p, c)
                if not p.model:
                    raise ValueError("Model kimliği girin.")
            elif p.provider != "api" and (not p.model or (c.voice or p.voice) == "default"):
                raise ValueError("Model ve ses kimliği girin.")


def source_metrics(c, stats):
    if not c.source:
        return {"confidence": "missing", "source_start_delta_ms": None, "source_end_delta_ms": None}
    try:
        y = sound.decode(takes.read(c.source))
        lo, hi = sound.bounds(y)
    except (OSError, ValueError):
        return {"confidence": "low", "source_start_delta_ms": None, "source_end_delta_ms": None}
    return dict(
        confidence="energy",
        source_start_delta_ms=stats["start_delta_ms"] - round(lo / sound.MS),
        source_end_delta_ms=c.end - c.start + stats["end_delta_ms"] - round(hi / sound.MS),
    )


def assess(c, data, max_speed):
    # If the supplied reference cannot be measured, do not stretch automatically.
    limit = max_speed
    if c.source:
        try:
            sound.bounds(sound.decode(takes.read(c.source)))
        except (ValueError, OSError):
            limit = 1
    audio, stats = sound.prepare(data, c.end - c.start, limit)
    stats.update(source_metrics(c, stats))
    # This deterministic proxy measures fit, not acting or voice similarity.
    deviation = max(abs(stats["start_delta_ms"]), abs(stats["end_delta_ms"]))
    stats["window_ms"] = c.end - c.start
    stats["max_speed"] = max_speed
    stats["source"] = c.source
    stats["deviation_ms"] = deviation
    technical = max(0, 100 - round(deviation / 10) - round((stats["speed"] - 1) * 40))
    return takes.save(audio)["id"], stats, technical


def build(p, c, raw, round_no):
    cooked, stats, technical = assess(c, takes.read(raw), c.max_speed or p.max_speed)
    parent = next((a for a in c.candidates if a.take_id == c.parent_id), c.current())
    instructions = [p.session.common_note, c.direction]
    if parent:
        instructions.extend([", ".join(parent.tags), parent.note])
        if parent.at_ms is not None:
            instructions.append(f"{parent.at_ms} ms")
    p, c = route(p, c)
    return Candidate(
        raw=raw,
        audio=cooked,
        stats=stats,
        render_key=key(p, c),
        round=round_no,
        provider="recording" if c.take else p.provider,
        voice=c.voice or p.voice,
        text=c.text,
        style=c.style if p.tagged else "",
        parent=parent.take_id if parent else None,
        technical=technical,
        direction="\n".join(x for x in instructions if x)[:5000],
        recipe=recipe(p, c),
    )


def choose(p, c, fresh):
    old = c.current()
    if fresh:
        best = max(fresh, key=lambda a: a.technical)
        if (
            not old
            or old.rejected
            or old.render_key != best.render_key
            or (
                old.rating is None
                and old.model_score is None
                and score(old, "jury", c) is None
                and best.technical > (old.technical if old.technical is not None else -1)
            )
        ):
            c.selected = best.take_id
        c.candidates.extend(fresh)
        c.marked = False
        c.direction = ""
        c.parent_id = None
    return c.current()
