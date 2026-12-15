"""Review takes and edit a session without starting a server or importing models."""

from pathlib import Path

from . import engine, portable, providers, session
from .exchange import merge_csv, merge_scores, read_script, reviews, table
from .script import Project


def arguments(sub):
    sub.add_parser("characters")
    sub.add_parser("versions")
    v = sub.add_parser("restore")
    v.add_argument("key")
    v.add_argument("out", type=Path)
    v = sub.add_parser("snapshot")
    v.add_argument("project", type=Path)
    v.add_argument("--label", default="")
    v = sub.add_parser("character")
    v.add_argument("project", type=Path)
    v.add_argument("--name", required=True)
    v.add_argument("--alias", action="append", default=[])
    v.add_argument("--profile")
    v.add_argument("--original-cue")
    v.add_argument("--s3-voice")
    v = sub.add_parser("cast")
    v.add_argument("project", type=Path)
    v.add_argument("--character", action="append", required=True)
    v.add_argument("--audio", action="store_true")
    v.add_argument("--marked", action="store_true")
    v.add_argument("--speakers", nargs="+", choices=["camp", "ecapa", "wavlm"])
    v = sub.add_parser("assign")
    v.add_argument("project", type=Path)
    v.add_argument("out", type=Path)
    v.add_argument("--input", type=Path, required=True)
    v.add_argument("--marked", action="store_true")
    t = sub.add_parser("translate")
    t.add_argument("project", type=Path)
    t.add_argument("out", type=Path)
    t.add_argument("--task", choices=["translate", "adapt", "write"], default="translate")
    t.add_argument("--target", default="Türkçe")
    t.add_argument("--max-calls", type=int, required=True)
    v = sub.add_parser("profile")
    v.add_argument("project", type=Path)
    v.add_argument("out", type=Path)
    v.add_argument("--name", default="default")
    v.add_argument("--reference", type=Path)
    v.add_argument("--prompt", type=Path)
    v.add_argument("--transcript", default="")
    v.add_argument("--reference-offset", type=int, default=0)
    v.add_argument("--prompt-offset", type=int, default=0)
    v.add_argument("--length-ms", type=int, default=10000)
    v.add_argument("--tagged", action="store_true")
    for cmd in ("plan", "review", "merge", "scores", "csv", "render", "feedback", "pack", "unpack"):
        p = sub.add_parser(cmd)
        p.add_argument("project", type=Path)
        if cmd != "plan":
            p.add_argument("out", type=Path)
        if cmd in ("plan", "render"):
            p.add_argument("--reuse-identical", action="store_true")
            p.add_argument("--hybrid", action="store_true")
            p.add_argument("--s3-voice")
            p.add_argument("--s3-model")
            p.add_argument("--s3-gateway", choices=["openrouter", "fish"])
            p.add_argument("--s3-prompt", action="store_true")
            p.add_argument("--mode", choices=["marked", "mix", "next", "fill"])
            if cmd == "render":
                p.add_argument("--allow-reference", action="store_true")
                p.add_argument("--allow-missing", action="store_true")
                p.add_argument("--max-calls", type=int, default=0)
        elif cmd in ("merge", "scores"):
            p.add_argument("--input", type=Path, required=True)
        elif cmd == "review":
            p.add_argument("--cue", required=True)
            p.add_argument("--intensity", choices=["auto", "calm", "intense"])
            p.add_argument("--candidate")
            p.add_argument(
                "--action",
                choices=["choose", "approve", "unlock", "reject", "restore", "mark", "unmark"],
            )
            p.add_argument("--tag", action="append", dest="tags")
            for k in ("rating", "at-ms", "count", "steps"):
                p.add_argument("--" + k, type=int)
            for k in ("cfg", "max-speed"):
                p.add_argument("--" + k, type=float)
            for k in ("note", "direction", "voice", "style", "take"):
                p.add_argument("--" + k)


def review(project, args):
    p = project.model_copy(deep=True)
    c = next((c for c in p.cues if c.cue_id == args.cue), None)
    if not c:
        raise ValueError("Replik bulunamadı")
    a = next((a for a in c.candidates if a.take_id == (args.candidate or c.selected)), None)
    if args.candidate and not a:
        raise ValueError("Aday bulunamadı")
    action = args.action
    if c.locked and action not in (None, "unlock"):
        raise ValueError("Önce kilidi açın")
    if action == "unlock":
        c.locked = False
    for k in ("rating", "note", "at_ms", "tags"):
        value = getattr(args, k)
        if value is not None:
            if not a:
                raise ValueError("Puan ve not için aday gerekli")
            setattr(a, k, value)
            if k == "note":
                a.resolved = False
    for k in (
        "intensity",
        "count",
        "steps",
        "cfg",
        "direction",
        "max_speed",
        "voice",
        "style",
        "take",
    ):
        value = getattr(args, k)
        if value is not None:
            if c.locked:
                raise ValueError("Önce kilidi açın")
            setattr(c, k, value or None if k in ("take", "voice") else value)
    if action in ("choose", "approve", "reject", "restore"):
        if not a:
            raise ValueError("Aday gerekli")
        if action in ("choose", "approve"):
            if a.rejected or a.text != c.text:
                raise ValueError("Red veya metin uyuşmazlığı")
            c.selected = a.take_id
            c.marked = False
            c.locked = action == "approve"
            c.take = a.raw if a.provider == "recording" else None
        else:
            a.rejected = action == "reject"
            if a.rejected and c.selected == a.take_id:
                c.selected = None
    if action in ("mark", "unmark"):
        c.marked = action == "mark"
        c.parent_id = a.take_id if a and c.marked else None
    return Project.model_validate(p.model_dump())


def workspace_command(args):
    import json
    import subprocess

    from . import workspace as ws
    from .script import SPEAKER_MODELS, JuryOptions

    if args.cmd == "characters":
        return [
            dict(
                id=k,
                name=c.name,
                aliases=c.aliases,
                mode=c.profile.mode,
                sample=bool(ws.sample_key(c)),
            )
            for k, c in ws.library().items()
        ]
    if args.cmd == "versions":
        return ws.versions()
    if args.cmd == "restore":
        p = ws.restore(args.key)
    else:
        p = read_script(args.project)
    if args.cmd == "snapshot":
        return ws.snapshot(ws.Snapshot(project=p, label=args.label))
    if args.cmd == "character":
        original = None
        if args.original_cue:
            original = next((c.source for c in p.cues if c.cue_id == args.original_cue), None)
            if not original:
                raise ValueError("Özgün kesit bulunamadı")
        return ws.create_character(
            ws.Character(
                name=args.name,
                aliases=args.alias,
                profile=p.profiles[args.profile or p.voice],
                original=original,
                s3_voice=args.s3_voice or p.s3_voice,
                gateway=p.s3_gateway,
            )
        )
    if args.cmd == "cast":
        try:
            return ws.suggest(
                ws.Casting(
                    project=p,
                    characters=args.character,
                    marked=args.marked,
                    audio=args.audio,
                    options=JuryOptions(speakers=args.speakers or SPEAKER_MODELS),
                )
            )
        except subprocess.CalledProcessError as e:
            raise RuntimeError("Konuşmacı modelleri çalıştırılamadı") from e
    if args.cmd == "assign":
        choices = json.loads(args.input.read_text(encoding="utf-8-sig"))
        p = ws.assign(ws.Assignment(project=p, choices=choices, marked=args.marked))
    with args.out.open("x", encoding="utf8") as f:
        f.write(p.model_dump_json(indent=2))
    return dict(out=str(args.out))


def execute(args):
    if args.cmd in {"snapshot", "versions", "restore", "character", "characters", "cast", "assign"}:
        return workspace_command(args)
    if args.cmd == "unpack":
        return portable.unpack(args.project, args.out)
    p = read_script(args.project)
    if args.cmd == "pack":
        return portable.pack(p, args.out)
    if getattr(args, "mode", None):
        p.session.mode = args.mode
    if args.cmd in ("plan", "render"):
        if getattr(args, "reuse_identical", False):
            p.session.reuse_identical = True
        if args.hybrid:
            p.provider = "hybrid"
        if args.s3_voice:
            p.s3_voice = args.s3_voice
        if args.s3_gateway and p.s3_gateway != args.s3_gateway:
            p.s3_gateway = args.s3_gateway
            p.s3_model = "s3-pro-free" if args.s3_gateway == "fish" else "fish-audio/s3-pro:free"
            p.s3_prompt = False
            if not args.s3_voice:
                p.s3_voice = None
            for c in p.cues:
                if not c.locked:
                    c.s3_voice = None
        if args.s3_model:
            p.s3_model = args.s3_model
        if args.s3_prompt:
            p.s3_prompt = True
        p = Project.model_validate(p.model_dump())
        report = session.plan(p)
        if args.cmd == "plan":
            return report
        if report["reference_calls"] and not args.allow_reference:
            raise ValueError("Örnek ses ve döküm paylaşımı için --allow-reference gerekli")
        if report["remote_calls"] > args.max_calls:
            raise ValueError("API üst sınırı için --max-calls gerekli")
        allow_missing = bool(getattr(args, "allow_missing", False))
        session.preflight(p, report, allow_missing=allow_missing)
        auth = session.authorization(
            p,
            report,
            max_calls=args.max_calls,
            allow_reference=args.allow_reference,
            allow_missing=allow_missing,
        )
        spent = [0]

        def reserve():
            if spent[0] >= args.max_calls:
                raise engine.BudgetError("Onaylanan API çağrı sınırı doldu.")
            spent[0] += 1

        return engine.render(
            p,
            args.out,
            auth=auth,
            reserve_call=reserve,
            allow_missing=allow_missing,
        )
    result = {}
    if args.out.exists():
        raise FileExistsError(args.out)
    if args.cmd == "translate":
        count = sum(not c.locked and not c.take for c in p.cues)
        if (count + 19) // 20 > args.max_calls:
            raise ValueError("Çeviri çağrı sınırı aşıldı")
        p = providers.translate(p, args.target, args.task)
    if args.cmd == "profile":
        from . import vox
        from .script import Profile

        if min(args.reference_offset, args.prompt_offset) < 0 or not 100 <= args.length_ms <= 10000:
            raise ValueError("Kesit aralığı geçersiz")

        def store(path, offset):
            return vox.store(path.read_bytes(), offset, args.length_ms)["id"] if path else None

        mode = (
            ("both" if args.reference else "prompt")
            if args.prompt
            else ("voice" if args.reference else "design")
        )
        p.profiles[args.name] = Profile(
            mode=mode,
            reference=store(args.reference, args.reference_offset),
            prompt=store(args.prompt, args.prompt_offset),
            transcript=args.transcript,
        )
        p.provider = "vox"
        p.voice = args.name
        p.model = ""
        p.tagged = args.tagged
        p = Project.model_validate(p.model_dump())
    if args.cmd == "review":
        p = review(p, args)
    if args.cmd in ("merge", "scores"):
        merge = merge_csv if args.cmd == "merge" else merge_scores
        result = merge(p, args.input.read_text(encoding="utf-8-sig"))
        p = result.pop("project")
    with args.out.open("x", encoding="utf-8", newline="") as f:
        f.write(
            reviews(p)
            if args.cmd == "feedback"
            else table(p)
            if args.cmd == "csv"
            else p.model_dump_json(indent=2)
        )
    return dict(out=str(args.out), **result)
