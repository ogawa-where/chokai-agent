# ruff: noqa
# 暫定の型検査用スタブ（genlegacy.py で生成。実行時は legacy.py が同じ名前を向ける）。legacy.py と一緒に消す。
from app.usecases.planning.read.edit_request import from_spec as _legacy_from_spec
_from_spec = _legacy_from_spec
from app.usecases.planning.read.edit_request import absent_kind_removal as absent_kind_removal
from app.usecases.planning.read.edit_request import boundary_request as boundary_request
from app.usecases.planning.run.plan_edit import compact_edit_reply as compact_edit_reply
from app.usecases.planning.read.edit_request import ops_from_text as ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit as run_plan_edit
from app.usecases.planning.run.plan_edit import unchanged_time_reply as unchanged_time_reply
