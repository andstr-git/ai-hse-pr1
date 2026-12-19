"""Tests for the impact command: revision snapshots, diff attribution, callers, HTML."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from repo_map.cli import main

BASE = """DEFAULT = 1

class Box:
    def measure(self):
        return DEFAULT

@decorate
def decorated():
    return "first"

def trimmed():
    value = 1
    print(value)
    return value

def changed():
    return 1

def direct():
    return changed()

def indirect():
    return direct()

def reach():
    return changed() + direct()

if DEFAULT:
    def helper():
        return "first"
else:
    def helper():
        return "second"

def uses_helper():
    return helper()

def removed():
    return "previous"

def uses_removed():
    return removed()
"""

HEAD = """import copy

DEFAULT = 2

class Box(object):
    def measure(self):
        return DEFAULT * 2

@other_decorator
def decorated():
    return "first"

def trimmed():
    value = 1
    return value

def changed():
    return 2

def direct():
    return changed()

def indirect():
    return direct()

def reach():
    return changed() + direct()

if DEFAULT:
    def helper():
        return "first"
else:
    def helper():
        return "updated"

def uses_helper():
    return helper()

def uses_removed():
    return "current"

def added():
    return 3


def markup():
    return "<script>alert(1)</script>"
"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture(scope="module")
def revisions(tmp_path_factory):
    repo = tmp_path_factory.mktemp("impact-repo")
    git(repo, "init", "--quiet")
    git(repo, "config", "user.name", "Impact Tests")
    git(repo, "config", "user.email", "impact@example.invalid")
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "config", "core.hooksPath", str(repo / ".unused-hooks"))
    git(repo, "commit", "--quiet", "--no-gpg-sign", "--allow-empty", "-m", "Empty")
    package = repo / "pkg"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "tools.py").write_text(BASE, encoding="utf-8")
    (package / "empty.py").touch()
    git(repo, "add", "pkg")
    git(repo, "commit", "--quiet", "--no-gpg-sign", "-m", "Base commit")
    base = git(repo, "rev-parse", "HEAD")
    (package / "tools.py").write_text(HEAD, encoding="utf-8")
    (package / "newmod.py").write_text("def only_defined():\n    return 1\n", encoding="utf-8")
    (package / "empty_new.py").touch()
    git(repo, "add", "pkg")
    git(repo, "commit", "--quiet", "--no-gpg-sign", "-m", "Head commit")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "--quiet", "--detach", f"{base}^")
    return package, base, head


def run_cli(capsys, *args: str) -> tuple[int, str, str]:
    code = main([*args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def impact_json(capsys, package, base, head, *extra: str) -> dict:
    code, out, err = run_cli(
        capsys, "impact", "--root", str(package), "--base", base, "--head", head, *extra
    )
    assert (code, err) == (0, "")
    return json.loads(out)


def node_by_name(data: dict, name: str, revision: str = "head") -> dict:
    matches = [
        node
        for node in data["nodes"]
        if node["qualified_name"] == f"pkg.tools.{name}" and node["revision"] == revision
    ]
    assert len(matches) == 1, matches
    return matches[0]


def test_changed_definitions_and_callers(capsys, revisions):
    package, base, head = revisions
    data = impact_json(capsys, package, base, head)
    assert (data["schema_version"], data["base"], data["head"]) == (1, base, head)

    tools_module = next(
        n for n in data["nodes"] if n["qualified_name"] == "pkg.tools" and n["kind"] == "module"
    )
    assert (tools_module["change"], tools_module["depth"]) == ("modified", 0)
    assert tools_module["snippet"]["text"] == "import copy"

    box = node_by_name(data, "Box")
    assert (box["kind"], box["change"], box["snippet"]["text"]) == (
        "class",
        "modified",
        "class Box(object):",
    )
    measure = node_by_name(data, "Box.measure")
    assert (measure["kind"], measure["change"]) == ("method", "modified")
    assert measure["snippet"]["text"] == "        return DEFAULT * 2"

    decorated = node_by_name(data, "decorated")
    assert decorated["change"] == "modified"
    assert decorated["snippet"]["text"] == "@other_decorator"

    trimmed = node_by_name(data, "trimmed")
    assert trimmed["change"] == "modified"
    assert trimmed["snippet"]["line"] == trimmed["line"]
    assert trimmed["snippet"]["text"] == "def trimmed():"

    changed = node_by_name(data, "changed")
    assert changed["snippet"]["text"] == "    return 2"
    assert changed["snippet"]["line"] != changed["line"]

    added = node_by_name(data, "added")
    assert (added["change"], added["depth"]) == ("added", 0)

    direct = node_by_name(data, "direct")
    assert (direct["change"], direct["depth"]) == ("context", 1)
    indirect = node_by_name(data, "indirect")
    assert (indirect["change"], indirect["depth"]) == ("context", 2)
    reach = node_by_name(data, "reach")
    assert reach["depth"] == 1

    edge_pairs = {(e["from"], e["to"]) for e in data["edges"]}
    assert {"from": direct["id"], "to": changed["id"]} in data["edges"]
    assert {"from": indirect["id"], "to": direct["id"]} in data["edges"]
    assert {"from": reach["id"], "to": direct["id"]} in data["edges"]
    assert (changed["id"], changed["id"]) not in edge_pairs
    assert all(node["revision"] == "head" for node in data["nodes"])
    assert all(node["change"] != "removed" for node in data["nodes"])
    assert all(node["id"] for node in data["nodes"])


def test_duplicate_definition_and_determinism(capsys, revisions):
    package, base, head = revisions
    first = impact_json(capsys, package, base, head)
    second = impact_json(capsys, package, base, head)
    assert first == second
    helpers = [n for n in first["nodes"] if n["qualified_name"] == "pkg.tools.helper"]
    assert len(helpers) == 1
    helper = helpers[0]
    assert (helper["change"], helper["snippet"]["text"]) == ("modified", '        return "updated"')
    caller = node_by_name(first, "uses_helper")
    assert {"from": caller["id"], "to": helper["id"]} in first["edges"]
    ids = [node["id"] for node in first["nodes"]]
    assert len(ids) == len(set(ids))


def test_removed_definition_is_not_reported_in_part_one(capsys, revisions):
    package, base, head = revisions
    data = impact_json(capsys, package, base, head)
    assert all(n["qualified_name"] != "pkg.tools.removed" for n in data["nodes"])
    assert all(n["change"] != "removed" for n in data["nodes"])
    assert node_by_name(data, "uses_removed")["change"] == "modified"


def test_removed_definition_uses_base_revision_and_base_caller(capsys, revisions, tmp_path):
    package, base, head = revisions
    html_path = tmp_path / "removed.html"
    data = impact_json(capsys, package, base, head, "--html", str(html_path))
    base_lines = BASE.splitlines()
    removed_line = base_lines.index("def removed():") + 1
    caller_line = base_lines.index("def uses_removed():") + 1

    removed_nodes = [n for n in data["nodes"] if n["qualified_name"] == "pkg.tools.removed"]
    assert removed_nodes, "removed definition from BASE is missing"
    removed = removed_nodes[0]
    assert (removed["change"], removed["revision"], removed["kind"], removed["depth"]) == (
        "removed",
        "base",
        "function",
        0,
    )
    assert removed["file"] == "pkg/tools.py"
    assert removed["line"] == removed_line
    assert removed["snippet"] == {"line": removed_line, "text": "def removed():"}

    callers = [
        n
        for n in data["nodes"]
        if n["qualified_name"] == "pkg.tools.uses_removed" and n["revision"] == "base"
    ]
    assert len(callers) == 1
    caller = callers[0]
    assert (caller["change"], caller["depth"], caller["file"]) == ("context", 1, "pkg/tools.py")
    assert caller["line"] == caller_line
    assert caller["snippet"] == {"line": caller_line, "text": "def uses_removed():"}
    assert {"from": caller["id"], "to": removed["id"]} in data["edges"]

    head_caller = node_by_name(data, "uses_removed")
    assert (head_caller["change"], head_caller["depth"]) == ("modified", 0)
    assert all(
        not (edge["from"] == head_caller["id"] and edge["to"] == removed["id"])
        for edge in data["edges"]
    )

    markup = html_path.read_text(encoding="utf-8")
    embedded = json.loads(
        markup.split('<script id="impact-data" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
    )
    embedded_nodes = {(n["qualified_name"], n["revision"]): n for n in embedded["nodes"]}
    embedded_removed = embedded_nodes[("pkg.tools.removed", "base")]
    assert embedded_removed["context"] == [
        {"line": number, "text": base_lines[number - 1]}
        for number in range(max(1, removed_line - 6), min(len(base_lines), removed_line + 6) + 1)
    ]
    embedded_caller = embedded_nodes[("pkg.tools.uses_removed", "base")]
    assert [line["text"] for line in embedded_caller["source"]] == [
        "def uses_removed():",
        "    return removed()",
    ]
    assert embedded_caller["call_lines"] == [caller_line + 1]


def test_renamed_and_duplicate_removed_definitions(capsys, tmp_path):
    git(tmp_path, "init", "--quiet")
    git(tmp_path, "config", "user.name", "Impact Tests")
    git(tmp_path, "config", "user.email", "impact@example.invalid")
    git(tmp_path, "config", "core.autocrlf", "false")
    git(tmp_path, "config", "core.hooksPath", str(tmp_path / ".unused-hooks"))
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").touch()
    base_source = (
        "def old_name():\n"
        "    return 1\n"
        "\n"
        "if True:\n"
        "    def dup():\n"
        '        return "first"\n'
        "else:\n"
        "    def dup():\n"
        '        return "second"\n'
    )
    (package / "tools.py").write_text(base_source, encoding="utf-8")
    git(tmp_path, "add", "pkg")
    git(tmp_path, "commit", "--quiet", "--no-gpg-sign", "-m", "Base")
    base = git(tmp_path, "rev-parse", "HEAD")
    (package / "tools.py").write_text("def new_name():\n    return 1\n", encoding="utf-8")
    git(tmp_path, "add", "pkg")
    git(tmp_path, "commit", "--quiet", "--no-gpg-sign", "-m", "Head")
    head = git(tmp_path, "rev-parse", "HEAD")

    data = impact_json(capsys, package, base, head)
    old = [n for n in data["nodes"] if n["qualified_name"] == "pkg.tools.old_name"]
    assert len(old) == 1
    assert (old[0]["change"], old[0]["revision"], old[0]["depth"]) == ("removed", "base", 0)
    assert old[0]["snippet"] == {"line": 1, "text": "def old_name():"}

    new = node_by_name(data, "new_name")
    assert (new["change"], new["revision"], new["depth"]) == ("added", "head", 0)

    dups = [n for n in data["nodes"] if n["qualified_name"] == "pkg.tools.dup"]
    assert len(dups) == 2
    assert {(n["change"], n["revision"], n["depth"]) for n in dups} == {("removed", "base", 0)}
    assert {n["line"] for n in dups} == {5, 8}
    assert all(n["snippet"] == {"line": n["line"], "text": "    def dup():"} for n in dups)
    assert len({n["id"] for n in dups}) == 2


def test_empty_diff_and_package_absent_from_checkout(capsys, revisions):
    package, base, head = revisions
    assert not package.exists()
    empty = impact_json(capsys, package, base, base)
    assert (empty["nodes"], empty["edges"]) == ([], [])
    added = impact_json(capsys, package, base, head)
    assert any(n["qualified_name"] == "pkg.tools" for n in added["nodes"])


def test_new_file_and_empty_file(capsys, revisions):
    package, base, head = revisions
    data = impact_json(capsys, package, base, head)
    new_module = next(
        n for n in data["nodes"] if n["qualified_name"] == "pkg.newmod" and n["kind"] == "module"
    )
    assert (new_module["change"], new_module["depth"]) == ("added", 0)
    only_defined = next(
        n for n in data["nodes"] if n["qualified_name"] == "pkg.newmod.only_defined"
    )
    assert only_defined["change"] == "added"
    empty_module = next(
        n for n in data["nodes"] if n["qualified_name"] == "pkg.empty_new" and n["kind"] == "module"
    )
    assert empty_module["change"] == "added"
    assert empty_module["snippet"] == {"line": 1, "text": ""}


def test_root_at_repository_root(capsys, revisions):
    package, base, head = revisions
    code, out, err = run_cli(
        capsys,
        "impact",
        "--root",
        str(package.parent),
        "--base",
        base,
        "--head",
        head,
    )
    assert (code, err) == (0, "")
    data = json.loads(out)
    root_name = package.parent.name
    assert any(n["qualified_name"] == f"{root_name}.pkg.tools.changed" for n in data["nodes"])
    assert all(n["file"].startswith("pkg/") for n in data["nodes"])


def test_errors(capsys, revisions, tmp_path):
    package, base, head = revisions
    code, out, err = run_cli(
        capsys, "impact", "--root", str(package), "--base", base, "--head", "missing-rev"
    )
    assert (code, out) == (1, "")
    assert "missing-rev" in err

    code, out, err = run_cli(
        capsys,
        "impact",
        "--root",
        str(package.parent / "absent-pkg"),
        "--base",
        base,
        "--head",
        head,
    )
    assert (code, out) == (2, "")
    assert err

    outside = tmp_path / "outside"
    outside.mkdir()
    code, out, err = run_cli(
        capsys, "impact", "--root", str(outside), "--base", base, "--head", head
    )
    assert (code, out) == (2, "")
    assert err


def test_html_report_and_stdout(capsys, revisions, tmp_path):
    package, base, head = revisions
    html_path = tmp_path / "impact.html"
    with_html = impact_json(capsys, package, base, head, "--html", str(html_path))
    plain = impact_json(capsys, package, base, head)
    assert with_html == plain
    markup = html_path.read_text(encoding="utf-8")
    assert "<!doctype html" in markup.lower()
    assert "http://" not in markup and "https://" not in markup
    assert "Head commit" in markup
    assert 'data-depth="1"' in markup and 'data-depth="2"' in markup
    assert "context" in markup and "get_openapi_path" not in markup
    assert base in markup and head in markup
    assert "BOX" not in markup  # statuses come from text labels, not bare uppercase constants
    assert "добавлено" in markup and "изменено" in markup and "вызывающий" in markup
    assert "<script>alert(1)</script>" not in markup
    assert "<script>alert(1)<\\/script>" in markup
    assert "node-children" in markup
    assert "max-height: 50vh" in markup
    assert "box-sizing: border-box; overflow: auto" in markup
    assert markup.count("min-width: 0") == 2
    assert ".code-line.call" in markup
    embedded = json.loads(
        markup.split('<script id="impact-data" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
    )
    embedded_nodes = {n["qualified_name"]: n for n in embedded["nodes"]}
    direct = embedded_nodes["pkg.tools.direct"]
    assert [line["text"] for line in direct["source"]] == [
        "def direct():",
        "    return changed()",
    ]
    assert direct["call_lines"] == [direct["source"][1]["line"]]
    changed = embedded_nodes["pkg.tools.changed"]
    assert changed["depth"] == 0 and changed["change"] == "modified"
    assert "source" not in changed and changed["context"]
    assert len(changed["context"]) <= 2 * 6 + 1
    assert "call_lines" not in changed
    assert "source" not in embedded_nodes["pkg.tools"]


def test_html_write_error(capsys, revisions, tmp_path):
    package, base, head = revisions
    directory = tmp_path / "not-a-file"
    directory.mkdir()
    code, out, err = run_cli(
        capsys,
        "impact",
        "--root",
        str(package),
        "--base",
        base,
        "--head",
        head,
        "--html",
        str(directory),
    )
    assert (code, out) == (1, "")
    assert err


def test_help_lists_impact():
    result = subprocess.run(
        [sys.executable, "-m", "repo_map.cli", "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert "impact" in result.stdout
