import argparse
import json
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import headless, providers, queue, session
from .exchange import read_script, split
from .script import SPEAKER_MODELS, JuryOptions, Project


def agent(allow):
    from mcp.server.fastmcp import FastMCP

    from .web import submit

    server = FastMCP("Dublaj Studio")

    @server.tool()
    def voices() -> dict:
        """Available providers and local voice names."""
        return providers.available()

    @server.tool()
    def validate(project: Project) -> dict:
        """Validate a timed dubbing project without synthesis."""
        return dict(count=len(project.cues), end_ms=max(c.end for c in project.cues))

    @server.tool()
    def status(job_id: str) -> list:
        """Return progress for a known nonempty job ID."""
        if not job_id:
            raise ValueError("Missing id")
        return queue.listing(job_id)

    @server.tool()
    def plan(project: Project) -> dict:
        """Estimate a single round without synthesis, translation, or network calls."""
        return session.plan(project)

    if allow:

        @server.tool()
        def render(project: Project, max_calls: int = 0, allow_reference: bool = False) -> str:
            """Queue synthesis. Remote synthesis can incur charges. Requires a running worker."""
            return submit(project, max_calls, allow_reference)

    server.run()


def main():
    parser = argparse.ArgumentParser(prog="dublaj")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("studio")
    s.add_argument("--workers", type=int, choices=range(5), default=1)
    s.add_argument("--port", type=int, default=8766)
    s.add_argument("--inspect", type=Path)
    s.add_argument("--open", action="store_true")
    s.add_argument("--scenes", type=Path, help="Private scene index")
    s.add_argument("--open-scenes", action="store_true", help="Open scene review at startup")
    sub.add_parser("models").add_argument("names", nargs="*")
    sub.add_parser("doctor")
    sub.add_parser("worker")
    sub.add_parser("mcp").add_argument("--allow-render", action="store_true")
    headless.arguments(sub)
    asr = sub.add_parser("transcribe")
    asr.add_argument("media", type=Path)
    asr.add_argument("out", type=Path)
    asr.add_argument(
        "--model", choices=["base", "small", "medium", "large-v3-turbo", "large-v3"], default="base"
    )
    asr.add_argument("--language")
    for cmd_name in ("cutscene", "video"):
        cinema = sub.add_parser(cmd_name)
        cinema.add_argument("media", type=Path)
        cinema.add_argument("out", type=Path)
        cinema.add_argument("--script", type=Path)
        cinema.add_argument("--layout", help="Channel order, e.g. C,L,R,SL,SR")
        cinema.add_argument("--channel", type=str.upper)
        cinema.add_argument("--music", type=Path)
        cinema.add_argument("--effects", type=Path)
        cinema.add_argument("--language", default="en")
        cinema.add_argument(
            "--asr",
            choices=["base", "small", "medium", "large-v3", "large-v3-turbo"],
            default="medium",
        )
    recut = sub.add_parser("recut")
    recut.add_argument("project", type=Path)
    recut.add_argument("out", type=Path)
    recut.add_argument("--marked", action="store_true")
    scene = sub.add_parser("split")
    scene.add_argument("media", type=Path)
    scene.add_argument("script", type=Path)
    scene.add_argument("out", type=Path)
    scene.add_argument("--merge", action="store_true")
    scene.add_argument("--center", action="store_true")
    jury = sub.add_parser("jury")
    jury.add_argument("project", type=Path)
    jury.add_argument("out", type=Path, nargs="?")
    jury.add_argument("--preview", action="store_true")
    jury.add_argument("--phase", choices=["source", "screen", "final"], default="screen")
    jury.add_argument("--speakers", nargs="+", choices=SPEAKER_MODELS, default=SPEAKER_MODELS)
    jury.add_argument("--marked", action="store_true")
    jury.add_argument("--scope", choices=["mission", "cutscene"], default="mission")
    jury.add_argument("--top-k", type=int, choices=range(1, 17))
    jury.add_argument("--model", choices=["moss4", "moss8"], default="moss8")
    jury.add_argument("--asr", choices=["large-v3", "medium", "large-v3-turbo"], default="large-v3")
    jury.add_argument("--cap", type=int, choices=[1, 2, 4, 8, 16], default=16)
    jury.add_argument("--precision", choices=["auto", "native", "nf4"], default="auto")
    moss = sub.add_parser("analyze")
    moss.add_argument("clips", type=Path)
    moss.add_argument("--model", choices=["moss4", "moss8"], default="moss8")
    moss.add_argument("--score", action="store_true")
    moss.add_argument("--cap", type=int, choices=[1, 2, 4, 8, 16], default=16)
    moss.add_argument("--precision", choices=["auto", "native", "nf4"], default="auto")
    vc = sub.add_parser("rvc")
    vc.add_argument("audio", type=Path)
    vc.add_argument("out", type=Path)
    vc.add_argument("--model", required=True)
    vc.add_argument("--pitch", type=int, default=0)
    vc.add_argument("--index-rate", type=float, default=0.3)
    take = sub.add_parser("take")
    take.add_argument("audio", type=Path)
    args = parser.parse_args()
    if args.cmd in ("transcribe", "analyze"):
        kind = "ASR" if args.cmd == "transcribe" else "MOSS"
        from .runtime import interpreter

        exe = interpreter(kind) if not os.getenv("DUBLAJ_IN_STAGE") else None
        if exe:
            env = {
                k: v
                for k, v in os.environ.items()
                if not (k.startswith("DUBLAJ_") and k.endswith("_KEY"))
            }
            env.pop(f"DUBLAJ_{kind}_PYTHON", None)
            env["DUBLAJ_IN_STAGE"] = kind
            raise SystemExit(subprocess.call([exe, "-m", "dublaj", *sys.argv[1:]], env=env))
    if args.cmd == "studio":
        import uvicorn

        from .web import create_app

        if args.open_scenes and not args.scenes:
            parser.error("--open-scenes requires --scenes")
        inspected = None
        if args.inspect:
            target = args.inspect
            if target.is_dir():
                candidate = target / "project.json"
                if candidate.is_file():
                    target = candidate
                else:
                    parser.error(
                        "İnceleme için bir proje dosyası (.json/.csv/.srt) veya içinde project.json bulunan bir klasör verin."
                    )
            try:
                inspected = read_script(target)
            except (OSError, ValueError) as exc:
                parser.error(f"İnceleme dosyası açılamadı: {exc}")
        app = create_app(args.workers, inspected, args.scenes)
        if args.open or args.open_scenes:
            view = "/scenes.html" if args.open_scenes else "/"
            threading.Timer(
                1.3, webbrowser.open, args=[f"http://127.0.0.1:{args.port}{view}"]
            ).start()
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
        )
    elif args.cmd == "models":
        from . import catalog

        if not args.names:
            catalog.menu()
        for name in args.names:
            if name in catalog.weights:
                catalog.install_weights(name, providers.models())
                continue
            if name not in catalog.voices:
                parser.error("Unknown voice. Run dublaj models")
            catalog.install(name, providers.models())
    elif args.cmd in ("rvc", "take"):
        from . import takes

        source = takes.import_audio(args.audio)
        if args.cmd == "take":
            print(json.dumps(source))
        else:
            if args.out.exists():
                raise FileExistsError(args.out)
            result = takes.convert(
                takes.Convert(
                    take=source["id"],
                    model=args.model,
                    pitch=args.pitch,
                    index_rate=args.index_rate,
                )
            )
            with args.out.open("xb") as f:
                f.write(takes.read(result["id"]))
            print(json.dumps(result))
    elif args.cmd == "worker":
        queue.worker(threading.Event())
    elif args.cmd == "transcribe":
        from .exchange import transcribe
        from .runtime import gpu

        with gpu():
            transcribe(args.media, args.out, args.model, args.language)
    elif args.cmd in ("cutscene", "video", "recut"):
        from . import cutscene

        try:
            if args.cmd in ("cutscene", "video"):
                print(cutscene.prepare(args))
            else:
                if args.out.exists():
                    raise FileExistsError(args.out)
                p = cutscene.recut(read_script(args.project), args.marked)
                with args.out.open("x", encoding="utf-8") as f:
                    f.write(p.model_dump_json(indent=2))
                print(args.out)
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
            parser.error(str(exc))
    elif args.cmd == "split":
        split(read_script(args.script), args.media, args.out, args.merge, args.center)
    elif args.cmd == "jury":
        from .jury import preview, run

        try:
            options = JuryOptions(**{k: getattr(args, k) for k in JuryOptions.model_fields})
            project = read_script(args.project)
            if args.preview:
                print(json.dumps(preview(project, options), ensure_ascii=False, indent=2))
            elif args.out is None:
                parser.error("Jüri için yeni bir çıktı klasörü gerekli")
            else:
                print(run(project, options, args.out))
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
            parser.error(str(exc))
    elif args.cmd == "analyze":
        from .moss import analyze
        from .runtime import gpu

        with gpu():
            print(analyze(args.clips, args.model, args.cap, args.precision, args.score))
    elif args.cmd == "doctor":
        print(json.dumps(providers.available(), indent=2))
    elif args.cmd == "mcp":
        agent(args.allow_render)
    else:
        import zipfile

        try:
            print(json.dumps(headless.execute(args), ensure_ascii=False))
        except zipfile.BadZipFile:
            parser.error("Geçersiz veya bozuk özel proje paketi (ZIP okunamadı).")
        except (ValueError, OSError, KeyError, RuntimeError, EOFError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
