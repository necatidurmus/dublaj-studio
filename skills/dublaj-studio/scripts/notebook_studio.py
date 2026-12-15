"""Notebook adapter to the same headless CLI. Importing it starts no work."""

import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path


class NotebookStudio:
    def __init__(self, root, home):
        self.root = Path(root).resolve()
        self.home = Path(home).resolve()
        venv_python = (
            self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        )
        if venv_python.is_file():
            self.python = venv_python
        else:
            self.python = Path(os.environ.get("DUBLAJ_PYTHON") or sys.executable)
        self.runs = self.home / "runs"
        self.runs.mkdir(exist_ok=True, parents=True)
        self.current = None
        self.history = []
        self.pending = None

    def run(self, *args, parse=True, secrets=None):
        env = dict(os.environ, DUBLAJ_HOME=str(self.home), DUBLAJ_PYTHON=str(self.python))
        if secrets:
            env.update(secrets)
        proc = subprocess.run(
            [
                sys.executable,
                str(self.root / "skills/dublaj-studio/scripts/studio.py"),
                *map(str, args),
            ],
            check=True,
            env=env,
            cwd=self.root,
            text=True,
            stdout=subprocess.PIPE if parse else None,
            encoding="utf8",
        )
        return json.loads(proc.stdout) if parse else None

    def unique(self, suffix=""):
        return self.runs / (uuid.uuid4().hex + suffix)

    def activate(self, path):
        path = Path(path).resolve()
        data = json.loads(path.read_text(encoding="utf8"))
        if not data.get("cues"):
            raise ValueError("Proje boş")
        if self.current:
            self.history.append(self.current)
        self.current = path
        self.pending = None
        print(data["title"], len(data["cues"]), "replik", path)

    def load(self, archive):
        dest = self.unique(".json")
        self.run("unpack", Path(archive).resolve(), dest)
        self.activate(dest)

    def data(self):
        if self.current is None:
            raise ValueError("Önce özel proje paketini aç")
        return json.loads(self.current.read_text(encoding="utf8"))

    def cue(self, index):
        rows = self.data()["cues"]
        if not 1 <= index <= len(rows):
            raise ValueError(f"Replik numarası 1–{len(rows)} arasında olmalı")
        return rows[index - 1]

    def listen(self, index):
        from IPython.display import Audio, display

        def play(key):
            if not re.fullmatch("[a-f0-9]{64}", key):
                raise ValueError("Geçersiz kayıt")
            raw = (self.home / "takes" / (key + ".wav")).read_bytes()
            if hashlib.sha256(raw).hexdigest() != key:
                raise ValueError("Kayıt özeti hatalı")
            display(Audio(data=raw, autoplay=False))

        cue = self.cue(index)
        print(index, cue["speaker"], cue["start"], "→", cue["end"], "ms", cue["text"])
        if cue.get("source"):
            print("Özgün", cue.get("source_text", ""))
            play(cue["source"])
        for i, a in enumerate(cue["candidates"], 1):
            print(
                "✓" if a["take_id"] == cue.get("selected") else " ",
                i,
                a["provider"],
                "Tur",
                a["round"],
                "Teknik",
                a.get("technical"),
                "Kişisel",
                a.get("rating"),
                "Model",
                a.get("model_score"),
                "Jüri",
                (a.get("jury") or {}).get("status"),
                "Red" if a.get("rejected") else "",
                a.get("note", ""),
            )
            play(a["audio"])

    def review(
        self, index, candidate, rating=None, note=None, action=None, count=None, direction=None
    ):
        cue = self.cue(index)
        if not 1 <= candidate <= len(cue["candidates"]):
            raise ValueError("Aday numarası bulunamadı")
        take = cue["candidates"][candidate - 1]
        dest = self.unique(".json")
        args = [
            "review",
            self.current,
            dest,
            "--cue",
            cue["cue_id"],
            "--candidate",
            take["take_id"],
        ]
        for key, value in dict(
            rating=rating, note=note, action=action, count=count, direction=direction
        ).items():
            if value is not None:
                args.append(f"--{key}={value}")
        self.run(*args)
        self.activate(dest)

    def plan(self, mode="marked", share=False):
        self.pending = None
        args = ["--mode", mode] + (["--reuse-identical"] if share else [])
        report = self.run("plan", self.current, *args)
        fingerprint = hashlib.sha256(self.current.read_bytes()).hexdigest()
        self.pending = (fingerprint, args, report, self.unique())
        print(
            {
                k: report[k]
                for k in (
                    "total",
                    "routes",
                    "synthesis_calls",
                    "reused",
                    "remote_calls",
                    "reference_calls",
                )
            }
        )
        for i, item in enumerate(report["items"], 1):
            if item["count"]:
                print(
                    i,
                    item["provider"],
                    item["voice"],
                    item["count"],
                    "aday",
                    "örnek gönderilir" if item["sends_reference"] else "",
                )
        return report

    def render(self, max_calls=0, allow_reference=False):
        if not self.pending:
            raise ValueError("Önce planı incele")
        fingerprint, args, report, folder = self.pending
        if fingerprint != hashlib.sha256(self.current.read_bytes()).hexdigest():
            raise ValueError("Proje değişti, planı yenile")
        if report["remote_calls"] > max_calls or (
            report["reference_calls"] and not allow_reference
        ):
            raise ValueError("Çağrı sınırı veya örnek paylaşımı onaylanmadı")
        secrets = {}
        if report["remote_calls"]:
            from getpass import getpass

            for provider in ("openrouter", "fish", "elevenlabs"):
                if report["routes"].get(provider):
                    key = f"DUBLAJ_{provider.upper()}_KEY"
                    if not os.getenv(key):
                        secrets[key] = getpass(provider + " anahtarı ")
        options = ["--max-calls", max_calls] + (["--allow-reference"] if allow_reference else [])
        result = self.run("render", self.current, folder, *args, *options, secrets=secrets)
        self.activate(folder / "project.json")
        print("İnceleme", result["review"], "Eksik", result["missing"], folder / "mix.wav")

    def jury(self, phase="screen", model="moss8", cap=16, marked=False, execute=False):
        scope = "cutscene" if self.data().get("scene_mix") else "mission"
        args = ["--phase", phase, "--model", model, "--cap", cap, "--scope", scope]
        if marked:
            args.append("--marked")
        preview = self.run("jury", self.current, "--preview", *args)
        print(preview)
        if execute and preview["ready"]:
            folder = self.unique()
            self.run("jury", self.current, folder, *args, parse=False)
            self.activate(folder / "project.json")

    def export(self):
        dest = self.unique(".zip")
        self.run("pack", self.current, dest)
        return dest
