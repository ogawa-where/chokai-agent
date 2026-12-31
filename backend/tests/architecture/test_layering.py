"""依存規則の機械的検証"""

from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"

FORBIDDEN_IN_LOWER = ("langchain", "langgraph", "openai", "app.usecases", "app.routers", "fastapi")
# DB（crud）・静的な知識（catalog）・外部 API（clients）は互いに import しない（いまの実際の依存どおり）
LOWER_LAYERS = ("crud", "catalog", "clients")
# usecases は LLM を持つが Web フレームワークは知らない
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
    """langchain-openai を保持するのは usecases 層だけ"""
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
    assert s.rerank_enabled is False  # 単機構成の既定
    assert s.no_hit_threshold == 0.85
    assert s.top_k_default == 5
    assert s.top_k_retry == 3
    assert s.embed_device == "cpu"  # GPU は LLM が使うので、埋め込みは cpu
    assert s.rrf_k == 60
    assert s.dense_model == "cl-nagoya/ruri-v3-310m"
    assert s.sparse_model == "BAAI/bge-m3"
    assert s.knowledge_dir.is_dir()


def test_cli_goes_through_usecases():
    """CLI も薄い入口に保つ"""
    _assert_layer("cli", FORBIDDEN_IN_ROUTERS)


# planning/ の向き：core → read → apply → write → run（上は下を import してよい。下は上を import しない）
PLANNING = APP / "usecases" / "planning"
PLANNING_LAYERS = ("core", "read", "apply", "write", "run")
PLANNING_PKG = "app.usecases.planning"


def _planning_edges() -> dict[str, set[str]]:
    """planning の各モジュール -> import している planning のモジュール（関数の中の import も含む）。"""
    modules = {
        ".".join(p.relative_to(PLANNING).with_suffix("").parts): p
        for p in PLANNING.rglob("*.py")
        if p.name != "__init__.py"
    }
    edges: dict[str, set[str]] = {m: set() for m in modules}
    for name, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            targets: list[str] = []
            if isinstance(node, ast.ImportFrom) and node.module:
                targets.append(node.module)
                targets += [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                targets += [a.name for a in node.names]
            for target in targets:
                if not target.startswith(PLANNING_PKG + "."):
                    continue
                rel = target[len(PLANNING_PKG) + 1 :]
                while rel and rel not in modules:
                    rel = rel.rpartition(".")[0]
                if rel and rel != name:
                    edges[name].add(rel)
    return edges


def test_planning_subpackages_point_one_way():
    for name, deps in _planning_edges().items():
        layer = name.split(".")[0]
        assert layer in PLANNING_LAYERS, f"{name}: planning の直下に置かず、5 つのサブパッケージのどれかへ"
        for dep in deps:
            dep_layer = dep.split(".")[0]
            assert dep_layer in PLANNING_LAYERS and PLANNING_LAYERS.index(dep_layer) <= PLANNING_LAYERS.index(layer), (
                f"{name} -> {dep}: 下の層（{layer}）が上の層（{dep_layer}）を import している"
            )


def test_planning_every_module_is_in_a_subpackage():
    flat = [p.name for p in PLANNING.glob("*.py") if p.name != "__init__.py"]
    assert flat == []


def test_planning_has_no_import_cycles():
    """関数の中の import を含めて、planning のモジュール同士の import に循環が無い。"""
    edges = _planning_edges()
    state: dict[str, int] = {}

    def visit(node: str, path: list[str]) -> None:
        state[node] = 1
        for dep in sorted(edges[node]):
            assert state.get(dep) != 1, "循環: " + " -> ".join([*path, node, dep])
            if dep not in state:
                visit(dep, [*path, node])
        state[node] = 2

    for module in sorted(edges):
        if module not in state:
            visit(module, [])


def _usecase_imports(path: Path) -> list[str]:
    """関数の中の import も含めて、import している名前（`from m import x` は m と m.x の両方）。"""
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names += [node.module] + [f"{node.module}.{a.name}" for a in node.names]
    return names


USECASES = APP / "usecases"
USECASES_PKG = "app.usecases"
# 直下のモジュール（i18n.py など）はパッケージではないので、サブパッケージの一覧から外す
USECASE_PACKAGES = tuple(sorted(p.name for p in USECASES.iterdir() if p.is_dir() and (p / "__init__.py").exists()))


def _package_of(module: str) -> str | None:
    """`app.usecases.X...` の X（サブパッケージ名）。直下のモジュールや usecases の外は None。"""
    parts = module.split(".")
    if parts[:2] != ["app", "usecases"] or len(parts) < 3 or parts[2] not in USECASE_PACKAGES:
        return None
    return parts[2]


def _package_edges() -> dict[str, dict[str, list[str]]]:
    """サブパッケージ -> import 先のサブパッケージ -> import している場所（関数の中の import を含む）。"""
    edges: dict[str, dict[str, list[str]]] = {p: {} for p in USECASE_PACKAGES}
    for pkg in USECASE_PACKAGES:
        for path in (USECASES / pkg).rglob("*.py"):
            for mod in _usecase_imports(path):
                dep = _package_of(mod)
                if dep and dep != pkg:
                    edges[pkg].setdefault(dep, []).append(f"{path.relative_to(APP)}: {mod}")
    return edges


# usecases/__init__.py の「パッケージの依存の向き」のうち、import してはいけない先。
# 向きが変わったら、この表と usecases/__init__.py の案内を一緒に直す。
FORBIDDEN_PACKAGE_DEPS: dict[str, tuple[str, ...]] = {
    "accounts": tuple(p for p in USECASE_PACKAGES if p != "accounts"),
    "backends": tuple(p for p in USECASE_PACKAGES if p != "backends"),
    "dialogue": ("accounts", "answers", "chat_turn", "geo", "records"),
    "answers": ("accounts", "backends", "chat_turn", "geo", "records"),
    "geo": ("accounts", "answers", "backends", "chat_turn", "dialogue"),
    "records": ("accounts", "geo"),
    # planning は呼ばれる側。会話の記録・ターンの制御・認証・接続は知らない
    "planning": ("accounts", "backends", "chat_turn", "records"),
    "answer_check": ("accounts", "backends", "chat_turn", "geo", "records"),
}


def test_package_rules_name_existing_packages():
    """規則に書いた名前が実在する（パッケージを移したのに規則を直し忘れると、効かない規則が通り続ける）。"""
    named = set(FORBIDDEN_PACKAGE_DEPS)
    for deps in FORBIDDEN_PACKAGE_DEPS.values():
        named.update(deps)
    assert named <= set(USECASE_PACKAGES), sorted(named - set(USECASE_PACKAGES))


def test_layer_rules_name_existing_modules():
    """`app.…` で書いた禁止先が、実在するパッケージ・モジュールを指している。"""
    rules = (
        FORBIDDEN_IN_LOWER,
        FORBIDDEN_IN_USECASES,
        FORBIDDEN_IN_ROUTERS,
        FORBIDDEN_IN_CORE,
        tuple(f"app.{layer}" for layer in LOWER_LAYERS),
    )
    for rule in rules:
        for name in rule:
            if name.startswith("app."):
                target = APP.joinpath(*name.split(".")[1:])
                assert target.is_dir() or target.with_suffix(".py").exists(), f"{name} が存在しない"


def test_usecase_packages_follow_the_documented_direction():
    edges = _package_edges()
    for pkg, forbidden in FORBIDDEN_PACKAGE_DEPS.items():
        for dep in forbidden:
            assert dep not in edges[pkg], f"{pkg} -> {dep}: {edges[pkg][dep][:3]}"


def test_accounts_and_backends_use_no_other_usecases_modules():
    """accounts は i18n だけ、backends は何も、usecases の他のモジュールを import しない。"""
    allowed = {"accounts": {"app.usecases.i18n"}, "backends": set()}
    for pkg, ok in allowed.items():
        for path in (USECASES / pkg).rglob("*.py"):
            for mod in _usecase_imports(path):
                if mod.startswith(USECASES_PKG + ".") and _package_of(mod) != pkg:
                    assert mod in ok or any(mod.startswith(o + ".") for o in ok), f"{pkg}/{path.name}: {mod}"


def test_planning_does_not_know_its_callers():
    """planning は呼ばれる側。会話の記録（records）・ターンの制御（chat_turn）・routers などを import しない。"""
    callers = tuple(f"{USECASES_PKG}.{n}" for n in FORBIDDEN_PACKAGE_DEPS["planning"]) + ("app.routers",)
    seen = 0
    for path in (USECASES / "planning").rglob("*.py"):
        seen += 1
        for mod in _usecase_imports(path):
            assert not any(mod == c or mod.startswith(c + ".") for c in callers), f"{path.name}: {mod}"
    assert seen > 0


def test_preferences_are_written_only_through_save_preferences():
    """嗜好の書き込み（set_preferences）は user_preferences.save_preferences だけが呼ぶ（読んだ値と比べて最新へ当てる入口。丸ごと上書きを増やさない）。"""
    callers = []
    for path in (APP / "usecases").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set_preferences"
            ):
                callers.append(str(path.relative_to(APP)))
    assert callers == ["usecases/records/user_preferences.py"], callers
