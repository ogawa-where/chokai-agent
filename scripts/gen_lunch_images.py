"""お昼の場所ごとに1枚、Codex の image_gen で生成する（gen_activity_images.py と同じ方針）。
出力: .superpowers/images/lunch/out/LUNCH-xxxx.png と manifest.json。jpg への変換は frontend/public/images/lunch/ へ別に行う。"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "chokai_knowledge" / "data"
D = Path("/home/haruka/apps/chokai-agent/.superpowers/images/lunch")
OUT = D / "out"
OUT.mkdir(parents=True, exist_ok=True)
spots = json.load(open(ROOT / "lunch_spots.json"))["spots"]
sites = (
    {s["id"]: s for s in json.load(open(ROOT / "site_geo.json"))["sites"]} if (ROOT / "site_geo.json").exists() else {}
)
manifest = json.load(open(OUT / "manifest.json")) if (OUT / "manifest.json").exists() else {}
only = set(sys.argv[1:])
for s in spots:
    sid = s["id"]
    if only and sid not in only:
        continue
    png = OUT / f"{sid}.png"
    if png.exists() and png.stat().st_size > 10000:
        continue
    site = sites.get(s["site_id"], {})
    prompt = (
        "Generate ONE photorealistic travel photo (landscape, 4:3, ~1024x768) that gives a visitor a feel for having lunch at this place "
        "in Chokai Quasi-National Park (Akita/Yamagata, northern Japan). Save it as "
        f"{sid}.png in the current directory. No text, no signage, no logos, no menus with readable writing, no readable faces "
        "(people may appear small and from behind). Natural light, daytime. Show the kind of meal or the setting described, "
        "kept plausible and modest for a rural Japanese facility; do not invent famous buildings or landmarks. "
        "If you have no image-generation tool, reply NO_IMAGE_TOOL and create nothing. "
        f"\nPlace (Japanese): {s['name']['ja']}\nKind: {s['kind']}\nWhat to enjoy: {s['experience']['ja']}\nFood: {s['food']['ja']}\n"
        f"Location: {site.get('name_ja', '')}\n"
    )
    t0 = time.time()
    subprocess.run(
        [
            "codex",
            "exec",
            "--skip-git-repo-check",
            "-m",
            "gpt-6.1-sol",
            "--sandbox",
            "workspace-write",
            "-C",
            str(OUT),
            "-o",
            str(D / "last.txt"),
            prompt,
        ],
        stdin=subprocess.DEVNULL,
        stdout=open(D / "stream.log", "a"),
        stderr=subprocess.STDOUT,
        timeout=900,
    )
    ok = png.exists() and png.stat().st_size > 10000
    manifest[sid] = {
        "name": s["name"]["ja"],
        "prompt": prompt,
        "ok": ok,
        "seconds": round(time.time() - t0),
        "generated_at": time.strftime("%Y-%m-%d"),
    }
    json.dump(manifest, open(OUT / "manifest.json", "w"), ensure_ascii=False, indent=1)
    print(f"{sid} {'ok' if ok else 'FAIL'} {round(time.time() - t0)}s", flush=True)
