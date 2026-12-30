"""検索インデックス（密＋疎）を構築してキャッシュに保存する。`make index` から呼ぶ。

キャッシュの識別子はコーパスの内容とモデル名だけで決まり、実行デバイスを含まない。
したがって GPU で作ったキャッシュを、CPU で動く backend コンテナがそのまま読み込む。
CPU では約20分かかる再構築が、GPU では数分で終わる（ナレッジを更新したときに使う）。

    EMBED_DEVICE=cuda python -m app.core.build_index [--force]
"""

from __future__ import annotations

import argparse
import sys
import time

from app.catalog.knowledge_store import KnowledgeStore
from app.core.settings import get_settings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="キャッシュがあっても作り直す")
    args = ap.parse_args()

    settings = get_settings()
    if settings.embed_device.startswith("cuda"):
        import torch

        if not torch.cuda.is_available():
            print("CUDA が使えない。EMBED_DEVICE=cpu で実行するか GPU を確認する", file=sys.stderr)
            return 1

    t0 = time.time()
    store = KnowledgeStore(settings)
    store.ensure_index(force_rebuild=args.force)
    print(
        f"インデックス準備完了: {len(store.chunks)} チャンク / {time.time() - t0:.0f}秒 "
        f"(device={settings.embed_device}, fingerprint={store._fingerprint()}, cache={settings.cache_dir})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
