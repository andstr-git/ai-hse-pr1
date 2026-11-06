"""Mandatory name-resolution rules verified on real FastAPI code (commit 95f8322).

Complements tests/test_fastapi_smoke.py: each test maps to a row of the
"Обязательные правила" table in ASSIGNMENT.md.

Same run mode as the smoke tests:

    uv run pytest -q -m fastapi
"""

import json
import os
from pathlib import Path

import pytest

from repo_map.cli import main

ROOT = Path(
    os.environ.get("FASTAPI_ROOT", Path(__file__).resolve().parents[2] / "fastapi" / "fastapi")
)

pytestmark = [
    pytest.mark.fastapi,
    pytest.mark.skipif(not ROOT.is_dir(), reason=f"FastAPI checkout not found at {ROOT}"),
]


def query(capsys, *args: str) -> dict:
    assert main([*args, "--root", str(ROOT)]) == 0
    return json.loads(capsys.readouterr().out)


def test_dependency_injection_stays_unresolved(capsys):
    # fastapi/routing.py: dependant.call(**values) — the target is decided at runtime
    result = query(capsys, "callees", "fastapi.routing.run_endpoint_function")
    assert result["results"] == []
    unresolved = {(item["expression"], item["reason"]) for item in result["unresolved"]}
    assert ("dependant.call", "dynamic receiver") in unresolved


def test_references_include_reexport_import(capsys):
    result = query(capsys, "references", "fastapi.FastAPI")
    entries = {(r["kind"], r["file"]) for r in result["results"]}
    assert ("import", "fastapi/__init__.py") in entries


def test_self_method_call_in_init(capsys):
    # fastapi/applications.py:1018 — self.setup() расшифровывается как метод этого же класса
    result = query(capsys, "callees", "fastapi.applications.FastAPI.__init__")
    callees = {r["qualified_name"] for r in result["results"]}
    assert "fastapi.applications.FastAPI.setup" in callees


def test_class_call_targets_the_class_not_init(capsys):
    # fastapi/applications.py:984 — self.router = routing.APIRouter(...)
    result = query(capsys, "callees", "fastapi.applications.FastAPI.__init__")
    callees = {r["qualified_name"] for r in result["results"]}
    assert "fastapi.routing.APIRouter" in callees
    assert "fastapi.routing.APIRouter.__init__" not in callees


def test_nested_function_in_setup(capsys):
    # пример из задания: async def openapi внутри метода setup
    result = query(capsys, "definition", "fastapi.applications.FastAPI.setup.openapi")
    assert result["results"] == [
        {
            "qualified_name": "fastapi.applications.FastAPI.setup.openapi",
            "kind": "function",
            "file": "fastapi/applications.py",
            "line": 1108,
            "async": True,
        }
    ]
