"""Run the repository's CLI without changing the user's working directory."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    root = Path(os.getenv("DUBLAJ_STUDIO_ROOT", Path(__file__).resolve().parents[3])).resolve()
    python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    cli = shutil.which("dublaj")
    override = os.environ.get("DUBLAJ_PYTHON")
    if not (root / "dublaj" / "__main__.py").is_file() and cli and not override:
        command = [cli]
    else:
        command = [
            override or (str(python) if python.is_file() else sys.executable),
            "-P",
            "-m",
            "dublaj",
        ]
        if (root / "dublaj" / "__main__.py").is_file():
            os.environ["PYTHONPATH"] = os.pathsep.join(
                filter(None, [str(root), os.getenv("PYTHONPATH")])
            )
    return subprocess.call([*command, *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
