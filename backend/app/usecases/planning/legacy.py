"""暫定の別名表（chat_turn・conversations・saved_plans・intent_router・question_writer が、整理前のモジュール名・
関数名のまま import している名前を、いまの場所へ向ける）。これらのモジュールを新しい import に直したら、このファイルごと消す。

`planning/__init__.py` が import 時に有効にする。表は scratch の genlegacy.py で作った（手で足さない）。
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import sys

_PKG = "app.usecases.planning"

# 旧モジュール名 -> いまのモジュール（planning からの相対）
MOVED_MODULES = {
    "assemble": "core.assemble",
    "condition_phrases": "apply.condition_phrases",
    "condition_request": "write.condition_text",
    "dates": "core.dates",
    "directions": "write.directions",
    "edit_ops": "run.plan_edit",
    "edit_parse": "read.edit_parse",
    "edits": "run.edit_check",
    "engine": "run.engine",
    "experience": "write.experience",
    "feedback": "run.preference_feedback",
    "followup": "run.shown_plan_replies",
    "intake": "write.intake_cards",
    "origin": "core.origin",
    "out_of_area": "core.out_of_area",
    "peak": "core.peak",
    "preferences": "apply.preferences",
    "previous_plan": "write.previous_plan",
    "progress": "core.progress",
    "render": "write.render",
    "situational": "write.situational",
    "why_plan": "write.why_plan"
}

# 旧モジュール名 -> {旧い名前: (いまのモジュール, いまの名前)}（モジュールごと移ったうえで、名前だけ別の所へ行ったもの）
ALIASES = {
    "directions": {
        "rebuild": [
            "run.engine",
            "rebuild_for_direction"
        ]
    },
    "edit_ops": {
        "_from_spec": [
            "read.edit_request",
            "from_spec"
        ]
    },
    "edits": {
        "describe_change": [
            "core.plan_view",
            "describe_change"
        ],
        "run_edit": [
            "run.plan_edit",
            "run_edit"
        ],
        "title": [
            "core.plan_view",
            "title"
        ]
    }
}


def _attach(module, old: str) -> None:
    table = ALIASES.get(old)
    if not table or "__getattr__" in vars(module):
        return

    def __getattr__(name: str):
        if name in table:
            mod, real = table[name]
            return getattr(importlib.import_module(f"{_PKG}.{mod}"), real)
        raise AttributeError(f"module {module.__name__!r} has no attribute {name!r}")

    module.__getattr__ = __getattr__  # type: ignore[attr-defined]


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, old: str, new: str) -> None:
        self.old, self.new = old, new

    def create_module(self, spec):
        return importlib.import_module(f"{_PKG}.{self.new}")

    def exec_module(self, module) -> None:
        _attach(module, self.old)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(_PKG + "."):
            return None
        old = fullname[len(_PKG) + 1:]
        if old in MOVED_MODULES:
            return importlib.machinery.ModuleSpec(fullname, _AliasLoader(old, MOVED_MODULES[old]))
        if old in ALIASES:
            spec = importlib.machinery.PathFinder.find_spec(fullname, path)
            if spec is not None and spec.loader is not None:
                run = spec.loader.exec_module

                def exec_module(module, _run=run, _old=old) -> None:
                    _run(module)
                    _attach(module, _old)

                spec.loader.exec_module = exec_module  # type: ignore[method-assign]
            return spec
        return None


def install() -> None:
    if not any(isinstance(f, _Finder) for f in sys.meta_path):
        sys.meta_path.insert(0, _Finder())
