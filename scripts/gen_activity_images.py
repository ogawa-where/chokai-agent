"""体験ごとに1枚、Codex の image_gen で生成する。出力: out/ACT-xxxx.png と out/manifest.json。"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/home/haruka/apps/chokai-agent/chokai_knowledge/data")
D = Path(__file__).parent.parent / ".superpowers" / "images"
OUT = D / "out"
OUT.mkdir(parents=True, exist_ok=True)
acts = json.load(open(ROOT / "activities_seed.json"))["activities"]
sites = (
    {s["id"]: s for s in json.load(open(ROOT / "site_geo.json"))["sites"]} if (ROOT / "site_geo.json").exists() else {}
)
manifest = json.load(open(OUT / "manifest.json")) if (OUT / "manifest.json").exists() else {}
only = set(sys.argv[1:])
for a in acts:
    aid = a["id"]
    if only and aid not in only:
        continue
    png = OUT / f"{aid}.png"
    if png.exists() and png.stat().st_size > 10000:
        continue
    name = a["name"]["ja"]
    summary = (a.get("summary") or {}).get("ja", "")
    site_names = "、".join(sites[s].get("name_ja", "") for s in a.get("site_ids", []) if s in sites)
    season = ", ".join(f"{w.get('start')}–{w.get('end')}" for w in a.get("open_windows", []) if w.get("start"))
    io = a.get("indoor_outdoor", "")
    cat = a.get("category", "")
    tags = ", ".join(a.get("season_tags", []) or [])
    prompt = (
        "Generate ONE photorealistic travel photo (landscape, 4:3, ~1024x768) that gives a visitor a feel for this activity "
        "in Chokai Quasi-National Park (Akita/Yamagata, northern Japan). Save it as "
        f"{aid}.png in the current directory. No text, no signage, no logos, no readable faces (people may appear small "
        "and from behind if the activity involves people). Natural light, typical weather for the season. Keep the scenery plausible "
        "for the real place; do not invent buildings or landmarks. If you have no image-generation tool, reply NO_IMAGE_TOOL and create nothing. "
        f"\nActivity (Japanese): {name}\nSummary: {summary}\nPlaces: {site_names}\nCategory: {cat} / {io}\nSeason window: {season}\nSeason tags: {tags}\n"
    )
    t0 = time.time()
    r = subprocess.run(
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
    manifest[aid] = {
        "name": name,
        "prompt": prompt,
        "ok": ok,
        "seconds": round(time.time() - t0),
        "generated_at": time.strftime("%Y-%m-%d"),
    }
    json.dump(manifest, open(OUT / "manifest.json", "w"), ensure_ascii=False, indent=1)
    print(f"{aid} {'ok' if ok else 'FAIL'} {round(time.time() - t0)}s", flush=True)
