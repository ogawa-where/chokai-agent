"""［仮説］の値のグリッド。結果は eval/stage2/results/grid.json。"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim

OUT = Path(__file__).resolve().parent / "results"


def main(which: str = "all") -> None:
    OUT.mkdir(exist_ok=True)
    res: dict = {}
    path = OUT / "grid.json"
    if path.exists():
        res = json.loads(path.read_text())
    t0 = time.time()
    with sim.cpu_pool() as pool:

        def run(name, cfg, **kw):
            rs = sim.run_config(cfg, pool, **kw)
            s = sim.summarize(rs)
            by = {}
            for r in rs:
                by.setdefault(r.persona, []).append(r)
            s["by_persona"] = {k: sim.summarize(v) for k, v in by.items()}
            res[name] = {"cfg": cfg, **s}
            print(name, {k: v for k, v in s.items() if k != "by_persona"}, flush=True)
            return s

        if which in ("all", "weights"):
            for wc in (1.0, 2.0, 4.0):
                for wi in (0.5, 1.0):
                    run(f"E3 W_CHIP={wc} W_INF={wi}", {"W_CHIP": wc, "W_INF": wi})
                    run(f"E3rain W_CHIP={wc} W_INF={wi}", {"W_CHIP": wc, "W_INF": wi, "weather": "rain"})
        base = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
        if which in ("all", "engine"):
            for k, vals in (
                ("SECONDARY_MATCH", (0.2, 0.3, 0.5)),
                ("PAIR_MIN_SCORE", (0.3, 0.35, 0.4)),
                ("PAIR_WEIGHT", (0.3, 0.5, 0.7)),
                ("LIKED_MIN", (0.5, 1.0, 1.5)),
            ):
                for v in vals:
                    cfg = {**base, k: v}
                    run(f"{k}={v}", cfg)
                    run(f"{k}={v} rain", {**cfg, "weather": "rain"})
        if which in ("all", "shape"):
            for v in (0.5, 0.7, 0.85, 1.0):
                cfg = {**base, "RAIN_OUTDOOR": v}
                s = sim.shape_metrics(cfg, "rain", pool)
                e3 = sim.summarize(sim.run_config({**cfg, "weather": "rain"}, pool))
                res[f"RAIN_OUTDOOR={v}"] = {"cfg": cfg, "shape_rain": s, "E3rain": e3}
                print(f"RAIN_OUTDOOR={v}", s, e3, flush=True)
            for v in (0.0, 0.02, 0.05, 0.1):
                cfg = {**base, "MORNING_TOLERANCE": v}
                s = sim.shape_metrics(cfg, "fair", pool)
                sr = sim.shape_metrics(cfg, "rain", pool)
                res[f"MORNING_TOLERANCE={v}"] = {"cfg": cfg, "shape_fair": s, "shape_rain": sr}
                print(f"MORNING_TOLERANCE={v}", s, sr, flush=True)
            for k, vals in (("PAIR_MIN_SCORE", (0.3, 0.35, 0.4)), ("PAIR_WEIGHT", (0.3, 0.5, 0.7))):
                for v in vals:
                    cfg = {**base, k: v}
                    s = sim.shape_metrics(cfg, "fair", pool)
                    res[f"shape {k}={v}"] = {"cfg": cfg, "shape_fair": s}
                    print(f"shape {k}={v}", s, flush=True)
        if which in ("all", "e6"):
            for method in ("CD", "A"):
                for flip in (0.0, 0.1, 0.2):
                    for seed in (0, 1, 2):
                        run(
                            f"E6 method={method} flip={flip} seed={seed}",
                            {**base, "method": method, "flip": flip, "seed": seed},
                        )
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(f"done {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
