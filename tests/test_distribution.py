"""Offline consistency of bundled front ends, skill and notebook."""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_studio_bindings():
    static = ROOT / "dublaj" / "static"
    html = (static / "index.html").read_text(encoding="utf8")
    ids = re.findall(r'\sid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    scripts = re.findall(r'script src="/([^"]+)"', html)
    assert "workspace.js" in scripts and scripts[-1] == "studio.js"
    for name in scripts:
        source = (static / name).read_text(encoding="utf8")
        assert set(re.findall(r'\$\("([^"]+)"\)', source)) <= set(ids), name


def test_notebook_contains_source_only():
    data = json.loads((ROOT / "notebooks" / "Dublaj-Studio-Colab.ipynb").read_text(encoding="utf8"))
    assert data["nbformat"] == 4
    ids = set()
    for cell in data["cells"]:
        assert cell["id"] not in ids
        ids.add(cell["id"])
        if cell["cell_type"] == "code":
            assert cell["execution_count"] is None and not cell["outputs"]
            ast.parse("".join(cell["source"]))
    for name in ("studio.py", "notebook_studio.py"):
        ast.parse((ROOT / "skills" / "dublaj-studio" / "scripts" / name).read_text(encoding="utf8"))


def test_tutorial_lesson_preserves_timeline():
    from dublaj.exchange import merge_csv, read_script
    from dublaj.session import plan

    assets = ROOT / "skills" / "dublaj-rehberi" / "assets"
    p = read_script(assets / "ilk-sahne.csv")
    assert len(p.cues) == 3
    assert p.cues[1].end - p.cues[1].start == 1700
    assert p.cues[2].start - p.cues[1].end == 400
    result = merge_csv(p, (assets / "duzeltme.csv").read_text(encoding="utf8"))
    assert result["changed"] == ["ders_03"] and not result["skipped"]
    after = result["project"]
    assert after.cues[2].text == "Hâlâ vaktimiz var."
    assert [(c.cue_id, c.start, c.end) for c in after.cues] == [
        (c.cue_id, c.start, c.end) for c in p.cues
    ]
    after.provider = "hybrid"
    assert [i["provider"] for i in plan(after)["items"]] == ["openrouter", "vox", "vox"]
