"""Run with Python 3.11+ from the source distribution."""

import os
import subprocess
import sys
import venv
from pathlib import Path

from dublaj.catalog import menu, moss_source, select, voices


def main():
    os.chdir(Path(__file__).resolve().parent)
    if sys.version_info < (3, 11):
        raise SystemExit("Python 3.11+ required")

    def environment(name, extra=None):
        folder = Path(name)
        python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        marker = folder / ".dublaj-installed"
        if not python.exists():
            venv.create(folder, with_pip=True)
        if marker.exists():
            marker.unlink()
        package = ".[" + extra + "]" if extra else "."
        result = subprocess.run(
            [str(python), "-m", "pip", "install", package],
            text=True,
            capture_output=True,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            low = detail.lower()
            offline = any(
                token in low
                for token in (
                    "no matching distribution",
                    "could not find a version",
                    "newconnectionerror",
                    "connectionerror",
                    "temporary failure in name resolution",
                    "failed to establish a new connection",
                    "name or service not known",
                    "readtimeouterror",
                )
            )
            print("\nKurulum tamamlanamadi.", file=sys.stderr)
            if offline:
                print(
                    "Neden: Temel Python bagimliliklari indirilemedi (paket kaynagina ulasilamiyor).",
                    file=sys.stderr,
                )
                print(
                    "Model indirmemek yalnizca yapay zeka agirliklarini atlar; temel Python paketleri internet veya yerel paket onbellegi gerektirir.",
                    file=sys.stderr,
                )
            else:
                last_lines = "\n".join(detail.splitlines()[-6:])
                print(f"Neden: pip kurulumu hata verdi:\n{last_lines}", file=sys.stderr)
            print(
                "Yeniden denemek icin internet baglantisini (veya PIP_FIND_LINKS yerel onbellegini) kontrol edip python3 install.py ya da ./start.sh calistirin.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        marker.write_text(extra or "base", encoding="utf-8")
        return str(python)

    if len(sys.argv) > 1:
        import argparse

        parser = argparse.ArgumentParser()
        parser.add_argument(
            "--component", required=True, choices=["vox", "moss4", "moss8", "jury", "asr"]
        )
        component = parser.parse_args().component
        kind = "moss" if component.startswith("moss") else component
        python = environment(".venv-" + kind, kind)
        if kind == "moss":
            subprocess.run([python, "-m", "pip", "install", "--no-deps", moss_source], check=True)
        if kind == "jury":
            subprocess.run(
                [python, "-c", "from dublaj.jury_models import install; install('large-v3')"],
                check=True,
            )
        elif kind != "asr":
            subprocess.run([python, "-m", "dublaj", "models", component], check=True)
        return

    def ask(prompt, default=""):
        try:
            return input(prompt)
        except EOFError:
            print()
            return default
        except KeyboardInterrupt:
            print("\nKurulum iptal edildi.", file=sys.stderr)
            raise SystemExit(130)

    print("Dublaj Studio | VoxCPM2 / MOSS / Piper (GPL) / API")
    menu()
    print("Model kartlarini ve kullanim kosullarini kontrol edin.")
    while True:
        try:
            names = select(ask("Ses numaralari (orn. 1,2) [0]: ", "0"))
            break
        except ValueError as e:
            print(e)

    extras = []
    if any(n in voices for n in names):
        extras.append("local")
    if ask("MCP ajan destegi kurulsun mu? [e/H] ", "H").lower() == "e":
        extras.append("agent")
    python = environment(".venv", ",".join(extras))
    downloaders = {}
    if ask("Whisper ile otomatik sahne bolme kurulsun mu? [e/H] ", "H").lower() == "e":
        environment(".venv-asr", "asr")
    if (
        ask(
            "EN/TR juri modelleri ve Whisper large-v3 indirilsin mi? (MOSS ayrica secilir) [e/H] ",
            "H",
        ).lower()
        == "e"
    ):
        print("1 CAM++   2 ECAPA-TDNN   3 WavLM-SV")
        while True:
            numbers = ask("Konusmaci modelleri [1,2,3]: ", "1,2,3").replace(",", " ").split() or [
                "1",
                "2",
                "3",
            ]
            if all(n in ("1", "2", "3") for n in numbers):
                break
            print("Listeden numara secin")
        speakers = [
            name for i, name in enumerate(("camp", "ecapa", "wavlm"), 1) if str(i) in numbers
        ]
        jury = environment(".venv-jury", "jury")
        subprocess.run(
            [
                jury,
                "-c",
                "import sys; from dublaj.jury_models import install; install('large-v3',sys.argv[1:])",
                *speakers,
            ],
            check=True,
        )
    if "vox" in names:
        downloaders["vox"] = environment(".venv-vox", "vox")
    if any(n.startswith("moss") for n in names):
        moss = environment(".venv-moss", "moss")
        subprocess.run([moss, "-m", "pip", "install", "--no-deps", moss_source], check=True)
        downloaders.update(moss4=moss, moss8=moss)
    for name in names:
        subprocess.run([downloaders.get(name, python), "-m", "dublaj", "models", name], check=True)
    print("Baslat / Launch:", python, "-m dublaj studio --open")


if __name__ == "__main__":
    main()
