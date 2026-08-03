"""依存規則（R11 / 03編 §5）の機械的検証。"""
from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

FORBIDDEN_IN_CRUD = ("langchain", "langgraph", "openai", "app.usecases", "app.routers", "fastapi")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


def test_crud_knows_nothing_about_llm_or_upper_layers():
    for path in (APP / "crud").rglob("*.py"):
        for mod in _imports(path):
            assert not mod.startswith(FORBIDDEN_IN_CRUD), f"{path.name}: {mod}"


def test_schemas_is_the_end_of_dependencies():
    for path in (APP / "schemas").rglob("*.py"):
        for mod in _imports(path):
            assert not mod.startswith("app."), f"{path.name}: {mod}"


def test_settings_defaults_match_design_docs():
    from app.core.settings import Settings

    s = Settings()
    assert s.rerank_enabled is False  # R2: 単機構成の既定
    assert s.no_hit_threshold == 0.85  # R3
    assert s.top_k_default == 5  # R1
    assert s.top_k_retry == 3  # 03編 §3
    assert s.embed_device == "cpu"  # 03編 §1.2（GPUは LLM が使う）
    assert s.rrf_k == 60
    assert s.dense_model == "cl-nagoya/ruri-v3-310m"
    assert s.sparse_model == "BAAI/bge-m3"
    assert s.knowledge_dir.is_dir()
