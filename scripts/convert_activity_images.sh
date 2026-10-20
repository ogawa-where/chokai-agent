#!/usr/bin/env bash
# 生成した PNG（.superpowers/images/out または引数のディレクトリ）を frontend/public/images/activities/ の JPEG（幅 1280・品質 82）に変換し、
# manifest.json を書く（計画14）。Pillow はホストに無いので docker の python:3.12-slim で動かす。
set -euo pipefail
SRC=${1:-.superpowers/images/out}
DST=frontend/public/images/activities
mkdir -p "$DST"
docker run --rm -v "$PWD/$SRC:/src:ro" -v "$PWD/$DST:/dst" python:3.12-slim bash -c '
pip install -q pillow >/dev/null 2>&1
python - <<PY
import json, os
from pathlib import Path
from PIL import Image
src, dst = Path("/src"), Path("/dst")
manifest_in = json.load(open(src / "manifest.json")) if (src / "manifest.json").exists() else {}
out = {}
for png in sorted(src.glob("ACT-*.png")):
    aid = png.stem
    im = Image.open(png).convert("RGB")
    w, h = im.size
    if w > 1120:
        im = im.resize((1120, round(h * 1120 / w)), Image.LANCZOS)
    q = 82
    while True:
        im.save(dst / f"{aid}.jpg", "JPEG", quality=q, optimize=True, progressive=True)
        if (dst / f"{aid}.jpg").stat().st_size <= 250_000 or q <= 60:
            break
        q -= 6
    m = manifest_in.get(aid, {})
    out[aid] = {"alt": "イメージ（AI 生成）", "generated_at": m.get("generated_at", ""), "model": "gpt-image-2 (Codex image_gen)",
                "prompt": m.get("prompt", ""), "bytes": (dst / f"{aid}.jpg").stat().st_size, "quality": q}
json.dump(out, open(dst / "manifest.json", "w"), ensure_ascii=False, indent=1)
total = sum(v["bytes"] for v in out.values())
biggest = max(v["bytes"] for v in out.values()) if out else 0
print(f"{len(out)} images, total {total/1e6:.1f} MB, max {biggest/1e3:.0f} KB")
PY'
