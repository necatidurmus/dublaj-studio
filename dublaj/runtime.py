"""Only one local accelerator stage per device. Reuse Vox for an entire job."""

import base64
import contextlib
import json
import os
import subprocess
import sys
import threading

from filelock import FileLock

from . import providers

_local = threading.local()


def interpreter(stage):
    from pathlib import Path

    chosen = os.getenv(f"DUBLAJ_{stage}_PYTHON")
    if chosen:
        return chosen
    venv = Path(sys.prefix)
    if venv.name == ".venv":
        py = venv.with_name(".venv-" + stage.lower()) / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python"
        )
        if py.is_file():
            return str(py)
    return None


def gpu():
    home = providers.home()
    home.mkdir(parents=True, exist_ok=True)
    devices = os.getenv("CUDA_VISIBLE_DEVICES", "0").split(",")[0]
    device = "".join(x for x in devices if x.isalnum() or x == "-")
    return FileLock(home / f"gpu-{device}.lock", timeout=1800)


@contextlib.contextmanager
def provider_session():
    with contextlib.ExitStack() as stack:
        _local.stack = stack
        _local.child = None
        try:
            yield
        finally:
            _local.stack = None
            _local.child = None


def isolated_vox(project, cue):
    if not getattr(_local, "stack", None):
        with provider_session():
            return isolated_vox(project, cue)
    if _local.child is None:
        _local.stack.enter_context(gpu())
        env = {
            k: v
            for k, v in os.environ.items()
            if not (k.startswith("DUBLAJ_") and k.endswith("_KEY"))
        }
        child = subprocess.Popen(
            [interpreter("VOX") or sys.executable, "-u", "-m", "dublaj.runtime"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
        )
        _local.child = child

        def stop():
            child.stdin.close()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()

        _local.stack.callback(stop)
    child = _local.child
    spec = project.model_copy(update={"cues": [cue]})
    child.stdin.write(spec.model_dump_json().encode() + b"\n")
    child.stdin.flush()
    line = child.stdout.readline()
    if not line:
        raise RuntimeError("Vox işçisi kapandı")
    result = json.loads(line)
    if "error" in result:
        raise RuntimeError(result["error"])
    return base64.b64decode(result["audio"], validate=True)


if __name__ == "__main__":
    from . import vox
    from .script import Project

    output = sys.stdout.buffer
    with contextlib.redirect_stdout(sys.stderr):
        for line in sys.stdin.buffer:
            try:
                spec = Project.model_validate_json(line)
                data = vox.speak(spec, spec.cues[0])
                response = {"audio": base64.b64encode(data).decode()}
            except Exception as exc:
                response = {"error": type(exc).__name__}
            output.write(json.dumps(response).encode() + b"\n")
            output.flush()
