"""Impact report: definitions changed between two Git revisions and their callers."""

import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from repo_map import git
from repo_map.index import RepoIndex
from repo_map.model import Symbol

Key = tuple[str, str, str, int]  # (repo file, kind, qualified name, duplicate ordinal)


class ImpactError(Exception):
    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


class Revision:
    def __init__(self, name: str, commit: str, index: RepoIndex, repo_root: Path):
        self.name = name
        self.commit = commit
        self.index = index
        self.repo_root = repo_root
        self._lines: dict[str, list[str]] = {}

    def file_lines(self, file: str) -> list[str]:
        if file not in self._lines:
            self._lines[file] = git.show_file(self.repo_root, self.commit, file).splitlines()
        return self._lines[file]

    def line(self, file: str, number: int) -> str:
        lines = self.file_lines(file)
        if 1 <= number <= len(lines):
            return lines[number - 1]
        return ""


@dataclass
class ImpactNode:
    id: str
    qualified_name: str
    kind: str
    change: str
    revision: str
    file: str
    line: int
    depth: int
    snippet_line: int
    snippet_text: str
    start_line: int = 0
    end_line: int = 0

    def json(self) -> dict:
        return {
            "id": self.id,
            "qualified_name": self.qualified_name,
            "kind": self.kind,
            "change": self.change,
            "revision": self.revision,
            "file": self.file,
            "line": self.line,
            "depth": self.depth,
            "snippet": {"line": self.snippet_line, "text": self.snippet_text},
        }


@dataclass
class ImpactReport:
    base: Revision
    head: Revision
    subject: str
    nodes: list[ImpactNode]
    edges: list[dict[str, str]]
    data: dict


def _repo_file(root_rel: str, root_name: str, index_file: str) -> str:
    """Repository-relative path of a file the index sees relative to root.parent."""
    if root_rel in ("", "."):
        # The snapshot root is named after the repository root directory.
        return index_file.removeprefix(f"{root_name}/")
    parent = PurePosixPath(root_rel).parent
    if str(parent) in ("", "."):
        return index_file
    return f"{parent}/{index_file}"


def _occurrences(index: RepoIndex, root_rel: str, root_name: str) -> dict[Key, Symbol]:
    groups: dict[tuple[str, str, str], list[Symbol]] = {}
    for file_index in index.files.values():
        for symbol in file_index.symbols:
            file = _repo_file(root_rel, root_name, symbol.file)
            groups.setdefault((file, symbol.kind, symbol.qualified_name), []).append(symbol)
    result: dict[Key, Symbol] = {}
    for (file, kind, qualified_name), symbols in groups.items():
        for ordinal, symbol in enumerate(sorted(symbols, key=lambda s: s.line)):
            result[(file, kind, qualified_name, ordinal)] = symbol
    return result


def _attribute(
    index: RepoIndex,
    occurrences: dict[Key, Symbol],
    changed: dict[str, set[int]],
) -> tuple[set[Key], dict[Key, list[int]]]:
    """Map changed lines to definition keys; return touched keys and lines per key."""
    internal_for: dict[str, str] = {}
    key_for_symbol: dict[tuple[str, str, str, int], Key] = {}
    for key, symbol in occurrences.items():
        internal_for.setdefault(key[0], symbol.file)
        key_for_symbol[(symbol.file, symbol.kind, symbol.qualified_name, symbol.line)] = key
    touched: set[Key] = set()
    lines_by_key: dict[Key, list[int]] = {}
    for file, lines in changed.items():
        internal = internal_for.get(file)
        if internal is None:
            continue
        for line in sorted(lines):
            symbol = index.enclosing_symbol(internal, line)
            if symbol is None:
                continue
            key = key_for_symbol.get((symbol.file, symbol.kind, symbol.qualified_name, symbol.line))
            if key is None:
                continue
            touched.add(key)
            lines_by_key.setdefault(key, []).append(line)
    return touched, lines_by_key


def _index_at(repo_root: Path, commit: str, root_rel: str) -> RepoIndex:
    with tempfile.TemporaryDirectory(prefix="repo-map-impact-") as tmp:
        target = Path(tmp)
        if root_rel in ("", "."):
            root = target / repo_root.name
            root.mkdir()
            git.export_snapshot(repo_root, commit, root_rel, root)
        else:
            git.export_snapshot(repo_root, commit, root_rel, target)
            root = target / root_rel
            root.mkdir(parents=True, exist_ok=True)
        return RepoIndex.build(root)


def build_impact(root: Path, base_revision: str, head_revision: str) -> ImpactReport:
    try:
        repo_root, root_rel = git.find_repo_root(root)
    except git.NotAGitRepo as error:
        raise ImpactError(str(error), 2) from error
    try:
        base_commit = git.resolve_commit(repo_root, base_revision)
        head_commit = git.resolve_commit(repo_root, head_revision)
    except git.GitError as error:
        raise ImpactError(str(error), 1) from error
    if (
        git.tree_kind(repo_root, base_commit, root_rel) != "tree"
        and git.tree_kind(repo_root, head_commit, root_rel) != "tree"
    ):
        raise ImpactError(f"package directory not found in either revision: {root_rel}", 2)

    try:
        base_index = _index_at(repo_root, base_commit, root_rel)
        head_index = _index_at(repo_root, head_commit, root_rel)
        changes = git.diff_changes(repo_root, base_commit, head_commit, root_rel)
        subject = git.commit_subject(repo_root, head_commit)
    except git.GitError as error:
        raise ImpactError(str(error), 1) from error

    base = Revision("base", base_commit, base_index, repo_root)
    head = Revision("head", head_commit, head_index, repo_root)

    base_occ = _occurrences(base_index, root_rel, repo_root.name)
    head_occ = _occurrences(head_index, root_rel, repo_root.name)
    old_touched, _ = _attribute(base_index, base_occ, changes.old)
    new_touched, added_lines = _attribute(head_index, head_occ, changes.new)
    for key in head_occ:
        if key[0] in changes.added_files and key[1] == "module":
            new_touched.add(key)

    nodes: list[ImpactNode] = []
    by_revision_qname: dict[str, dict[str, list[ImpactNode]]] = {"base": {}, "head": {}}
    occ_by_qname: dict[str, dict[str, list[tuple[Key, Symbol]]]] = {"base": {}, "head": {}}
    for revision, occurrences in (("base", base_occ), ("head", head_occ)):
        for key, symbol in occurrences.items():
            occ_by_qname[revision].setdefault(symbol.qualified_name, []).append((key, symbol))

    def add_node(node: ImpactNode) -> None:
        nodes.append(node)
        by_revision_qname[node.revision].setdefault(node.qualified_name, []).append(node)

    for key, symbol in head_occ.items():
        file, kind, qualified_name, _ = key
        if key in base_occ:
            if key not in new_touched and key not in old_touched:
                continue
            change = "modified"
        else:
            if key not in new_touched:
                continue
            change = "added"
        node_lines = sorted(added_lines.get(key, []))
        snippet_line = node_lines[0] if node_lines else symbol.line
        add_node(
            ImpactNode(
                id=f"head:{file}:{symbol.line}:{qualified_name}",
                qualified_name=qualified_name,
                kind=kind,
                change=change,
                revision="head",
                file=file,
                line=symbol.line,
                depth=0,
                snippet_line=snippet_line,
                snippet_text=head.line(file, snippet_line),
                start_line=symbol.start_line,
                end_line=symbol.end_line,
            )
        )

    for key, symbol in base_occ.items():
        file, kind, qualified_name, _ = key
        if key in head_occ or (key not in old_touched and file not in changes.removed_files):
            continue
        add_node(
            ImpactNode(
                id=f"base:{file}:{symbol.line}:{qualified_name}",
                qualified_name=qualified_name,
                kind=kind,
                change="removed",
                revision="base",
                file=file,
                line=symbol.line,
                depth=0,
                snippet_line=symbol.line,
                snippet_text=base.line(file, symbol.line),
                start_line=symbol.start_line,
                end_line=symbol.end_line,
            )
        )

    for revision, source in (("base", base), ("head", head)):
        mapping = by_revision_qname[revision]
        included = set(mapping)
        layer = set(included)
        graph = source.index.graph.graph
        for depth in (1, 2):
            next_layer: set[str] = set()
            for qname in layer:
                if qname not in graph:
                    continue
                for caller in graph.predecessors(qname):
                    if caller not in included:
                        next_layer.add(caller)
            created: set[str] = set()
            for qname in sorted(next_layer):
                candidates = occ_by_qname[revision].get(qname)
                if not candidates:
                    continue
                key, symbol = min(candidates, key=lambda item: (item[1].file, item[1].line))
                file = key[0]
                add_node(
                    ImpactNode(
                        id=f"{revision}:{file}:{symbol.line}:{qname}",
                        qualified_name=qname,
                        kind=symbol.kind,
                        change="context",
                        revision=revision,
                        file=file,
                        line=symbol.line,
                        depth=depth,
                        snippet_line=symbol.line,
                        snippet_text=source.line(file, symbol.line),
                        start_line=symbol.start_line,
                        end_line=symbol.end_line,
                    )
                )
                created.add(qname)
            included |= created
            layer = created

    edges: set[tuple[str, str]] = set()
    for revision, source in (("base", base), ("head", head)):
        mapping = by_revision_qname[revision]
        for caller, callee in source.index.graph.graph.edges():
            for node_from in mapping.get(caller, []):
                for node_to in mapping.get(callee, []):
                    edges.add((node_from.id, node_to.id))

    nodes.sort(key=lambda n: (n.depth, n.revision, n.file, n.line, n.qualified_name, n.id))
    edge_list = [{"from": source, "to": target} for source, target in sorted(edges)]
    data = {
        "schema_version": 1,
        "base": base_commit,
        "head": head_commit,
        "nodes": [node.json() for node in nodes],
        "edges": edge_list,
    }
    return ImpactReport(base, head, subject, nodes, edge_list, data)


def run_impact(root: Path, base_revision: str, head_revision: str, html_path: Path | None):
    report = build_impact(root, base_revision, head_revision)
    if html_path is not None:
        from repo_map.report_html import render_report

        try:
            html_path.write_text(render_report(report), encoding="utf-8")
        except OSError as error:
            raise ImpactError(f"cannot write HTML report: {error}", 1) from error
    return report.data
