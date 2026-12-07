# ruff: noqa
# 暫定の型検査用スタブ（genlegacy.py で生成。実行時は legacy.py が同じ名前を向ける）。legacy.py と一緒に消す。
from app.usecases.planning.run.engine import rebuild_for_direction as _legacy_rebuild_for_direction
rebuild = _legacy_rebuild_for_direction
