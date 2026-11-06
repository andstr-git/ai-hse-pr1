"""Boundary-case tests (edge_pkg): everything from "can stay unresolved", plus no-false-edge cases.

Runs through the CLI subprocess, exactly like test_resolution.py, so both the index
and the JSON contract are checked.
"""

import json
from pathlib import Path

from test_resolution import run_query

from repo_map.index import RepoIndex

EDGE_PKG = Path(__file__).parent / "fixtures" / "edge_pkg"


def query(*args: str) -> dict:
    process = run_query(*args, root=EDGE_PKG)
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


def internal_callees(name: str) -> set[str]:
    result = query("callees", name)
    return {item["qualified_name"] for item in result["results"]}


def unresolved_callees(name: str) -> dict[str, str]:
    result = query("callees", name)
    return {item["expression"]: item["reason"] for item in result["unresolved"]}


# --- import forms and symbols --------------------------------------------------


def test_import_module_as_alias():
    assert internal_callees("edge_pkg.alias_mod.via_aliased_module") == {"edge_pkg.impl.worker"}


def test_module_symbol_definition():
    result = query("definition", "edge_pkg.impl")
    assert result["results"][0]["kind"] == "module"
    assert result["results"][0]["line"] == 1


def test_reexport_chain():
    result = query("definition", "edge_pkg.worker")
    assert result["symbol"] == "edge_pkg.impl.worker"


def test_duplicate_definitions_both_indexed():
    result = query("definition", "edge_pkg.dupes.pick.run")
    assert len(result["results"]) == 2
    assert len({item["line"] for item in result["results"]}) == 2


def test_async_symbol_kinds():
    send = query("definition", "edge_pkg.async_defs.AsyncClient.send")["results"][0]
    assert (send["kind"], send["async"]) == ("method", True)
    inner = query("definition", "edge_pkg.async_defs.outer.inner")["results"][0]
    assert (inner["kind"], inner["async"]) == ("function", True)
    assert {"edge_pkg.async_defs.outer.inner", "edge_pkg.async_defs.fetch"} <= internal_callees(
        "edge_pkg.async_defs.outer"
    )


def test_lambda_creates_no_symbol_and_body_call_belongs_to_module():
    assert internal_callees("edge_pkg.lambdas") == {"edge_pkg.impl.worker"}
    process = run_query("definition", "edge_pkg.lambdas.<lambda>", root=EDGE_PKG)
    assert process.returncode == 1
    assert "unknown symbol" in process.stderr


def test_calls_in_class_and_module_body():
    callers_of_worker = query("callers", "edge_pkg.impl.worker")["results"]
    assert "edge_pkg.class_body.Gate" in {item["qualified_name"] for item in callers_of_worker}
    calls_result = query("callers", "edge_pkg.class_body.module_call")["results"]
    callers_of_module_call = {item["qualified_name"]: item["kind"] for item in calls_result}
    assert callers_of_module_call.get("edge_pkg.class_body") == "module"


def test_path_between_unrelated_symbols_is_null():
    result = query("path", "edge_pkg.impl.make", "edge_pkg.local_scope.no_leak")
    assert result["path"] is None


# --- decorators ---------------------------------------------------------------


def test_decorated_def_line_is_not_decorator_line():
    result = query("definition", "edge_pkg.decorations.plain")
    assert result["results"][0]["line"] == 10


def test_call_inside_decorator_is_in_enclosing_scope():
    callers = query("callers", "edge_pkg.decorations.make_deco")["results"]
    assert "edge_pkg.decorations" in {item["qualified_name"] for item in callers}
    references = query("references", "edge_pkg.decorations.deco")["results"]
    assert any(
        ref["kind"] == "other" and ref["file"] == "edge_pkg/decorations.py" for ref in references
    )


# --- "can stay unresolved": no false edges -------------------------------------


def test_inherited_methods_and_super_stay_unresolved():
    assert internal_callees("edge_pkg.impl.Derived.run") == set()
    assert "super().step" in unresolved_callees("edge_pkg.impl.Derived.run")
    unresolved = unresolved_callees("edge_pkg.impl.Derived.fail")
    assert "self.missing" in unresolved
    assert unresolved["self.missing"] == "not defined in class"


def test_cls_dispatch_stays_unresolved():
    assert internal_callees("edge_pkg.impl.Handler.spawn") == set()
    assert "cls.announce" in unresolved_callees("edge_pkg.impl.Handler.spawn")


def test_self_in_nested_function():
    # self is captured from the enclosing method, so the edge is correct
    assert internal_callees("edge_pkg.impl.Deep.outer.inner") == {"edge_pkg.impl.Deep.step"}
    # a shadowing inner self parameter stays unresolved
    unresolved = unresolved_callees("edge_pkg.restrictions.Wrapper.method.inner")
    assert unresolved.get("self.report") == "dynamic receiver"


def test_function_local_imports():
    assert internal_callees("edge_pkg.local_scope.local_import") == {"edge_pkg.impl.worker"}
    # the local binding does not leak into the enclosing scope
    result = query("callees", "edge_pkg.local_scope.no_leak")
    assert result["results"] == []
    assert {item["reason"] for item in result["unresolved"]} == {"unknown name"}


def test_with_except_for_targets_are_local_names():
    with_call = unresolved_callees("edge_pkg.local_scope.with_read")
    assert with_call.get("handle.read") == "local variable"
    except_call = unresolved_callees("edge_pkg.local_scope.except_read")
    assert except_call.get("err.report") == "local variable"
    loop_call = unresolved_callees("edge_pkg.local_scope.loop_call")
    assert loop_call.get("worker") == "local variable"
    assert internal_callees("edge_pkg.local_scope.with_read") == set()


def test_match_capture_shadows_module_name():
    # outside the shadowing clauses the mandatory edge works
    assert internal_callees("edge_pkg.patterns.free_name") == {"edge_pkg.patterns.probe"}
    # a pattern capture shadows the module name: honest unresolved, no false edge
    unresolved = unresolved_callees("edge_pkg.patterns.dispatch")
    assert unresolved.get("probe") == "local variable"
    assert unresolved.get("rest") == "local variable"
    assert internal_callees("edge_pkg.patterns.dispatch") == set()


def test_getattr_and_dynamic_import_stay_unresolved():
    result = query("callees", "edge_pkg.restrictions.via_getattr")
    assert result["results"] == []
    assert {item["reason"] for item in result["unresolved"]} == {"unknown name"}

    result = query("callees", "edge_pkg.restrictions.via_dynamic_import")
    assert result["results"] == []
    assert "module.worker" in unresolved_callees("edge_pkg.restrictions.via_dynamic_import")
    external = {item["expression"]: item["target"] for item in result["external"]}
    assert any(expression.startswith("importlib.import_module") for expression in external)


def test_builtins_are_never_internal():
    result = query("callees", "edge_pkg.restrictions.builtin_call")
    assert result["results"] == []
    external = {item["target"] for item in result["external"]}
    assert "builtins.len" in external


# --- CLI behavior --------------------------------------------------------------


def test_nonexistent_root_exits_2(tmp_path):
    process = run_query("definition", "edge_pkg.impl", root=tmp_path / "missing")
    assert process.returncode == 2


def test_hidden_dirs_and_pycache_are_skipped(tmp_path):
    pkg = tmp_path / "skip_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__pycache__").mkdir(parents=True)
    (pkg / ".agents").mkdir()
    (pkg / "__pycache__" / "junk.py").write_text("JUNK = 1\n", encoding="utf-8")
    (pkg / ".agents" / "secret.py").write_text("SECRET = 1\n", encoding="utf-8")
    (pkg / "visible.py").write_text("def seen():\n    return 1\n", encoding="utf-8")

    index = RepoIndex.build(pkg)
    assert set(index.modules) == {"skip_pkg", "skip_pkg.visible"}
