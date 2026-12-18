import json
import os
import subprocess
from pathlib import Path

import pytest

BASE = """DEFAULT = 1

class Box:
    def measure(self):
        return DEFAULT

def removed():
    return "previous"

def uses_removed():
    return removed()

def changed():
    return 1

def direct():
    return changed()

def indirect():
    return direct()

def trimmed():
    value = 1
    print(value)
    return value

if DEFAULT:
    def helper():
        return "first"
else:
    def helper():
        return "second"

def uses_helper():
    return helper()
"""


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def revisions(tmp_path):
    git(tmp_path, "init", "--quiet")
    git(tmp_path, "config", "user.name", "Impact Tests")
    git(tmp_path, "config", "user.email", "impact@example.invalid")
    git(tmp_path, "config", "core.autocrlf", "false")
    git(tmp_path, "config", "core.hooksPath", str(tmp_path / ".unused-hooks"))
    git(tmp_path, "commit", "--quiet", "--no-gpg-sign", "--allow-empty", "-m", "Empty")

    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").touch()
    module = package / "tools.py"
    module.write_text(BASE, encoding="utf-8")
    git(tmp_path, "add", "pkg")
    git(tmp_path, "commit", "--quiet", "--no-gpg-sign", "-m", "Base")
    base = git(tmp_path, "rev-parse", "HEAD")

    head_source = (
        BASE.replace("DEFAULT = 1", "DEFAULT = 2")
        .replace("class Box:", "class Box(object):")
        .replace("return DEFAULT", "return DEFAULT * 2")
        .replace('def removed():\n    return "previous"\n\n', "")
        .replace("return removed()", 'return "current"')
        .replace("def changed():\n    return 1", "def changed():\n    return 2")
        .replace("    print(value)\n", "")
        .replace('return "second"', 'return "updated"')
        + "\n\ndef added():\n    return 3\n"
    )
    module.write_text(head_source, encoding="utf-8")
    git(tmp_path, "add", "pkg")
    git(tmp_path, "commit", "--quiet", "--no-gpg-sign", "-m", "Head")
    head = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "checkout", "--quiet", "--detach", base)
    return package, base, head


def impact(package, base, head, *options):
    return subprocess.run(
        [
            "repo-map",
            "impact",
            "--root",
            str(package),
            "--base",
            base,
            "--head",
            head,
            *options,
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )


def report(package, base, head, *options):
    result = impact(package, base, head, *options)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    data = json.loads(result.stdout)
    assert (data["schema_version"], data["base"], data["head"]) == (1, base, head)
    nodes = {node["id"]: node for node in data["nodes"]}
    assert len(nodes) == len(data["nodes"])
    for node in nodes.values():
        assert isinstance(node["id"], str) and node["id"]
        assert node["kind"] in {"module", "class", "function", "method"}
        assert node["depth"] in {0, 1, 2}
        assert node["line"] > 0 and node["snippet"]["line"] > 0
        commit = {"base": base, "head": head}[node["revision"]]
        source = subprocess.check_output(
            ["git", "-C", str(package.parent), "show", f"{commit}:{node['file']}"], text=True
        ).splitlines()
        snippet = node["snippet"]
        assert snippet["text"] == (source[snippet["line"] - 1] if source else "")
    for edge in data["edges"]:
        assert nodes[edge["from"]]["revision"] == nodes[edge["to"]]["revision"]
    return data


def node_for(data, name, revision="head", module="pkg.tools"):
    return next(
        node
        for node in data["nodes"]
        if node["qualified_name"] == f"{module}.{name}" and node["revision"] == revision
    )


def test_changed_definitions_and_callers(revisions):
    data = report(*revisions)
    assert data == report(*revisions)
    module = node_for(data, "tools", module="pkg")
    assert (module["kind"], module["change"], module["depth"]) == ("module", "modified", 0)
    for name, kind in {
        "Box": "class",
        "Box.measure": "method",
        "trimmed": "function",
    }.items():
        node = node_for(data, name)
        assert (node["kind"], node["change"], node["depth"]) == (kind, "modified", 0)
    assert node_for(data, "added")["change"] == "added"

    changed = node_for(data, "changed")
    direct = node_for(data, "direct")
    indirect = node_for(data, "indirect")
    assert (changed["change"], changed["depth"], changed["snippet"]["text"]) == (
        "modified",
        0,
        "    return 2",
    )
    assert (direct["change"], direct["depth"]) == ("context", 1)
    assert (indirect["change"], indirect["depth"]) == ("context", 2)
    assert {"from": direct["id"], "to": changed["id"]} in data["edges"]
    assert {"from": indirect["id"], "to": direct["id"]} in data["edges"]


def test_html_and_empty_diff(revisions, tmp_path):
    html = tmp_path / "impact.html"
    data = report(*revisions, "--html", str(html))
    assert data == report(*revisions)
    markup = html.read_text(encoding="utf-8").lower()
    assert "<!doctype html" in markup or "<html" in markup
    package, base, _ = revisions
    empty = report(package, base, base)
    assert empty["nodes"] == empty["edges"] == []


def test_duplicate_definition(revisions):
    data = report(*revisions)
    helpers = [node for node in data["nodes"] if node["qualified_name"] == "pkg.tools.helper"]
    assert len(helpers) == 1
    helper = helpers[0]
    caller = node_for(data, "uses_helper")
    assert (helper["change"], helper["snippet"]["text"]) == ("modified", '        return "updated"')
    assert {"from": caller["id"], "to": helper["id"]} in data["edges"]


def test_part1_has_only_head_nodes(revisions):
    data = report(*revisions)
    assert all(node["revision"] == "head" for node in data["nodes"])
    assert all(node["change"] != "removed" for node in data["nodes"])


@pytest.mark.parametrize("change", ["added", "removed"])
def test_package_absent_from_checkout(revisions, change):
    package, base, _ = revisions
    empty = git(package.parent, "rev-parse", f"{base}^")
    git(package.parent, "checkout", "--quiet", "--detach", empty)
    assert not package.exists()

    start, end, revision = (empty, base, "head") if change == "added" else (base, empty, "base")
    data = report(package, start, end)
    module = node_for(data, "tools", revision, "pkg")
    assert (module["kind"], module["change"], module["depth"]) == ("module", change, 0)


def test_cli_errors(revisions):
    package, base, _ = revisions
    result = impact(package, base, "missing-revision")
    assert (result.returncode, result.stdout) == (1, ""), result.stderr
    assert result.stderr
    result = impact(package.parent / "missing-package", base, base)
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert result.stderr


def test_removed_definitions(revisions):
    data = report(*revisions)
    removed = node_for(data, "removed", "base")
    caller = node_for(data, "uses_removed", "base")
    assert (removed["change"], removed["depth"], removed["snippet"]["text"]) == (
        "removed",
        0,
        "def removed():",
    )
    assert (caller["change"], caller["depth"]) == ("context", 1)
    assert node_for(data, "uses_removed")["change"] == "modified"
    assert {"from": caller["id"], "to": removed["id"]} in data["edges"]


def fastapi_revisions(base, head):
    default = Path(__file__).resolve().parents[2] / "fastapi" / "fastapi"
    package = Path(os.environ.get("FASTAPI_ROOT", default))
    if not package.is_dir():
        pytest.skip(f"FastAPI package not found at {package}")
    for commit in (base, head):
        try:
            git(package, "cat-file", "-e", f"{commit}^{{commit}}")
        except subprocess.CalledProcessError:
            pytest.skip(f"FastAPI checkout lacks commit {commit}")
    return package, base, head


def test_fastapi_openapi_change():
    revisions = fastapi_revisions(
        "6ab68c62b86c5d222659a37cb2abbd4a52136a94",
        "08dad5c69fbeac83616226b4d56b6c79b8683767",
    )
    data = report(*revisions)
    module = node_for(data, "utils", module="fastapi.openapi")
    assert (module["kind"], module["change"]) == ("module", "modified")
    changed = node_for(data, "get_openapi_path", module="fastapi.openapi.utils")
    direct = node_for(data, "get_openapi", module="fastapi.openapi.utils")
    indirect = node_for(data, "FastAPI.openapi", module="fastapi.applications")
    assert (changed["change"], changed["depth"], direct["depth"], indirect["depth"]) == (
        "modified",
        0,
        1,
        2,
    )
    assert {"from": direct["id"], "to": changed["id"]} in data["edges"]
    assert {"from": indirect["id"], "to": direct["id"]} in data["edges"]


def test_fastapi_removed_definition():
    revisions = fastapi_revisions(
        "87095aa581bdd0439c68ac0ec8744f1cb6e0b8df",
        "7bcb78d10d818b05791a34b41d6e84f0e8871013",
    )
    data = report(*revisions)
    removed = node_for(data, "get_flat_dependant", "base", "fastapi.dependencies.utils")
    caller = node_for(data, "get_openapi_path", "base", "fastapi.openapi.utils")
    assert (removed["change"], removed["file"], removed["depth"], caller["depth"]) == (
        "removed",
        "fastapi/dependencies/utils.py",
        0,
        1,
    )
    assert {"from": caller["id"], "to": removed["id"]} in data["edges"]
