"""End-to-end with real Blender: builds the demo character and runs the full pipeline.

Runs when Blender is available (blender on PATH, BONETOPIX_BLENDER, or the pip ``bpy`` module
in another interpreter given via BONETOPIX_BPY_PYTHON). Takes ~15 s on CPU with Cycles.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BPY_PY = os.environ.get("BONETOPIX_BPY_PYTHON")
BLENDER = shutil.which("blender") or os.environ.get("BONETOPIX_BLENDER")

pytestmark = pytest.mark.skipif(not (BPY_PY or (BLENDER and BLENDER != "bpy")),
                                reason="Blender not available")


def test_demo_build(tmp_path):
    demo = tmp_path / "demo"
    shutil.copytree(ROOT / "examples" / "demo", demo, ignore=shutil.ignore_patterns("build", "*.blend"))
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    if BPY_PY:
        subprocess.run([BPY_PY, str(ROOT / "tools/make_demo_scene.py"), str(demo / "demo.blend")], check=True, env=env)
        env["BONETOPIX_BLENDER"] = "bpy"
        py = BPY_PY
    else:
        subprocess.run([BLENDER, "-b", "--python", str(ROOT / "tools/make_demo_scene.py"), "--",
                        str(demo / "demo.blend")], check=True, env=env)
        env["BONETOPIX_BLENDER"] = BLENDER
        py = sys.executable
    r = subprocess.run([py, "-m", "bonetopix", "build", str(demo / "bonetopix.toml"), "--no-unity"],
                       env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    m = json.loads((demo / "build/sprites/demo.bonetopix.json").read_text())
    assert {c["name"] for c in m["clips"]} == {"idle_right", "idle_front", "walk_right", "walk_front",
                                              "attack_right", "attack_front"}
    walk = next(c for c in m["clips"] if c["name"] == "walk_right")
    # root motion removed (1.2 m per 1 s cycle) and the duplicate loop frame skipped: 24 frames / step 2 = 12
    assert abs(walk["moveSpeed"] - 1.2) < 0.05 and len(walk["frames"]) == 12 and walk["fps"] == 12
    attack = next(c for c in m["clips"] if c["name"] == "attack_right")
    assert attack["events"] == [{"frame": 5, "name": "hit"}] and not attack["loop"]
    assert 2 <= len(m["palette"]) <= 12
