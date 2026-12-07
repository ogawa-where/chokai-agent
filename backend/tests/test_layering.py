"""依存規則（R11 / 03編 §5）の機械的検証。"""
from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

FORBIDDEN_IN_LOWER = ("langchain", "langgraph", "openai", "app.usecases", "app.routers", "fastapi")
# DB（crud）・静的な知識（catalog）・外部 API（clients）は互いに import しない（いまの実際の依存どおり）
LOWER_LAYERS = ("crud", "catalog", "clients")
# usecases は LLM を持つが Web フレームワークは知らない（03編 §5）
FORBIDDEN_IN_USECASES = ("fastapi", "starlette", "app.routers")
# routers は薄く保つ。crud・catalog・clients への直接アクセスは usecases を飛ばすことになる
FORBIDDEN_IN_ROUTERS = ("langchain", "langgraph", "openai", "app.crud", "app.catalog", "app.clients")
# core は横断だが上位層は知らない
FORBIDDEN_IN_CORE = ("langchain", "langgraph", "openai", "app.usecases", "app.routers", "fastapi")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


def test_lower_layers_know_nothing_about_llm_or_upper_layers():
    for layer in LOWER_LAYERS:
        for path in (APP / layer).rglob("*.py"):
            for mod in _imports(path):
                assert not mod.startswith(FORBIDDEN_IN_LOWER), f"{layer}/{path.name}: {mod}"


def test_lower_layers_do_not_import_each_other():
    for layer in LOWER_LAYERS:
        others = tuple(f"app.{o}" for o in LOWER_LAYERS if o != layer)
        for path in (APP / layer).rglob("*.py"):
            for mod in _imports(path):
                assert not mod.startswith(others), f"{layer}/{path.name}: {mod}"


def _assert_layer(layer: str, forbidden: tuple[str, ...]):
    for path in (APP / layer).rglob("*.py"):
        for mod in _imports(path):
            assert not mod.startswith(forbidden), f"{layer}/{path.name}: {mod}"


def test_usecases_does_not_know_the_web_layer():
    _assert_layer("usecases", FORBIDDEN_IN_USECASES)


def test_routers_go_through_usecases():
    _assert_layer("routers", FORBIDDEN_IN_ROUTERS)


def test_core_does_not_know_upper_layers():
    _assert_layer("core", FORBIDDEN_IN_CORE)


def test_llm_client_lives_only_in_usecases():
    """langchain-openai を保持するのは usecases 層だけ（03編 §5 の依存規則）。"""
    holders = {
        path.relative_to(APP).parts[0]
        for path in APP.rglob("*.py")
        for mod in _imports(path)
        if mod.startswith(("langchain", "langgraph"))
    }
    assert holders == {"usecases"}


def test_schemas_is_the_end_of_dependencies():
    for path in (APP / "schemas").rglob("*.py"):
        for mod in _imports(path):
            assert not mod.startswith("app.") or mod.startswith("app.schemas."), f"{path.name}: {mod}"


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


def test_cli_goes_through_usecases():
    """CLI も薄い入口に保つ（設計書 2026-10-18 §3.3）。"""
    _assert_layer("cli", FORBIDDEN_IN_ROUTERS)
