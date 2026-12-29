"""Read the names and formulas in the TMDL files of a semantic model, with their place in the text. Python only."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

NAME = r"'(?:[^']|'')*'|[^\s'=.:]+"
OBJECT = re.compile(rf"(?P<indent>[\t ]*)(?P<ref>ref )?(?P<kind>[a-zA-Z]+) (?P<name>{NAME})[ \t]*(?P<equals>=)?")
PROPERTY = re.compile(r"(?P<indent>[\t ]*)(?P<kind>[a-zA-Z]+)[ \t]*(?P<mark>[:=])[ \t]*")
OBJECTS = {
    "table", "measure", "column", "hierarchy", "level", "partition", "expression", "function", "calculationItem", "role",
    "tablePermission", "columnPermission", "perspective", "perspectiveTable", "perspectiveMeasure", "perspectiveColumn",
    "perspectiveHierarchy", "variation", "relationship", "cultureInfo", "annotation", "extendedProperty", "calendar",
}
TABLE_KINDS = {"table", "tablePermission", "perspectiveTable"}
# Properties whose value is DAX.
DAX_PROPERTIES = {
    "formatStringDefinition", "detailRowsDefinition", "defaultDetailRowsDefinition", "statusExpression",
    "targetExpression", "trendExpression", "multipleOrEmptySelectionExpression", "noSelectionExpression",
}
DAX_OBJECTS = {"measure", "column", "calculationItem", "function", "tablePermission"}
DAX, M, OTHER = "dax", "m", "other"


class Line(NamedTuple):
    """One declaration or property outside of formulas."""
    kind: str
    name: str  # as written; "" for a property
    start: int  # of the name, or of the value of a property
    end: int
    table: str  # the table it is in
    is_ref: bool = False


class Formula(NamedTuple):
    language: str
    start: int
    end: int
    table: str  # the table it is in
    owner: str  # what it belongs to, to tell the user
    # The formula makes the table itself, so its columns do not exist yet.
    makes_table: bool = False


@dataclass
class Table:
    name: str
    columns: Dict[str, str] = field(default_factory=dict)  # lower case -> name
    measures: Dict[str, str] = field(default_factory=dict)
    hierarchies: Optional[Dict[str, str]] = field(default_factory=dict)  # None = not known


Names = Dict[str, Table]  # by lower-case name


def unquote(name: str) -> str:
    return name[1:-1].replace("''", "'") if name[:1] == "'" else name


def quote(name: str) -> str:
    return "'" + name.replace("'", "''") + "'" if re.search(r"[\s.=:']", name) or not name else name


def scan(text: str) -> Tuple[List[Line], List[Formula]]:
    """Declarations and formulas of one file."""
    if text.startswith("\ufeff"):
        lines, formulas = scan(text[1:])
        return ([l._replace(start=l.start + 1, end=l.end + 1) for l in lines],
                [f._replace(start=f.start + 1, end=f.end + 1) for f in formulas])
    lines: List[Line] = []
    formulas: List[Formula] = []
    parents: List[Tuple[int, str, str]] = []  # (indent, kind, name)
    raw = text.splitlines(keepends=True)
    offsets, total = [], 0
    for line in raw:
        offsets.append(total)
        total += len(line)
    offsets.append(total)

    def indent_of(line: str) -> int:
        return len(line) - len(line.lstrip("\t "))

    unit = next((indent_of(l) for l in raw if indent_of(l) and l.strip() and l[0] == " "), 1)
    row, partition_type = 0, ""
    while row < len(raw):
        line, at = raw[row], offsets[row]
        row += 1
        body = line.rstrip("\r\n")
        if not body.strip() or body.lstrip().startswith("///"):
            continue
        depth = indent_of(body)
        while parents and parents[-1][0] >= depth:
            parents.pop()
        table = next((n for _, k, n in reversed(parents) if k in TABLE_KINDS), "")
        match = OBJECT.match(body)
        equals, kind, owner = None, "", ""
        if match and match["kind"] in OBJECTS:
            kind, name = match["kind"], unquote(match["name"])
            lines.append(Line(kind, name, at + match.start("name"), at + match.end("name"), table, bool(match["ref"])))
            parents.append((depth, kind, name))
            owner = f"{kind} {name}"
            if kind in TABLE_KINDS:
                table = name
            if kind == "partition":
                partition_type = body[match.end():].strip()
            elif match["equals"]:
                equals = match.end("equals")
        else:
            match = PROPERTY.match(body)
            if not match:
                continue
            kind = match["kind"]
            owner = f"{parents[-1][1]} {parents[-1][2]}" if parents else kind
            if match["mark"] == "=":
                equals = match.end("mark")
            else:
                lines.append(Line(kind, "", at + match.end(), at + len(body), table))
        if equals is None:
            continue
        start, first = at + equals, body[equals:].strip()
        end = at + len(body)
        if first == "```":
            while row < len(raw) and raw[row].strip() != "```":
                row += 1
            end = offsets[row]
            row += 1
        elif not first:
            # A formula on its own lines stands two levels deeper than its declaration.
            last = row
            while row < len(raw) and (not raw[row].strip() or indent_of(raw[row]) >= depth + 2 * unit):
                row += 1
                if raw[row - 1].strip():
                    last = row
            row, end = last, offsets[last]
        partition = next((p for p in reversed(parents) if p[1] == "partition"), None)
        language, makes_table = OTHER, False
        if kind in DAX_PROPERTIES or kind in DAX_OBJECTS:
            language = DAX
        elif kind == "expression":
            language = M
        elif kind == "source" and partition:
            makes_table = partition_type == "calculated"
            language = DAX if makes_table else M
        formulas.append(Formula(language, start, end, table, owner, makes_table))
    return lines, formulas


def definition_of(folder: Path) -> Path:
    """The folder with the .tmdl files of a .SemanticModel, or of an exported TMDL folder."""
    found = folder / "definition" if (folder / "definition").is_dir() else folder
    if not any(found.rglob("*.tmdl")):
        raise ValueError(f"{folder} không có file .tmdl; hãy lưu báo cáo thành .pbip với định dạng TMDL")
    return found


def read_text(path: Path) -> str:
    """Line ends stay as they are."""
    return path.read_bytes().decode("utf-8")


def read_folder(folder: Path) -> Dict[Path, str]:
    return {p: read_text(p) for p in sorted(definition_of(folder).rglob("*.tmdl"))}


def names_in(texts: Dict[Path, str]) -> Names:
    names: Names = {}
    for path, text in texts.items():
        if path.parent.name == "cultures":
            continue
        for line in scan(text)[0]:
            if line.is_ref or not line.name:
                continue
            if line.kind == "table":
                names.setdefault(line.name.casefold(), Table(line.name))
            elif line.kind in ("measure", "column", "hierarchy") and line.table.casefold() in names:
                table = names[line.table.casefold()]
                where = {"measure": table.measures, "column": table.columns, "hierarchy": table.hierarchies}[line.kind]
                where[line.name.casefold()] = line.name
    return names


def level_columns(texts: Dict[Path, str]) -> Dict[Tuple[str, str, str], str]:
    """(table, hierarchy, level), all lower case -> the column of that level."""
    found: Dict[Tuple[str, str, str], str] = {}
    for text in texts.values():
        hierarchy = level = ""
        for line in scan(text)[0]:
            if line.name:
                hierarchy = line.name if line.kind == "hierarchy" else hierarchy
                level = line.name if line.kind == "level" else "" if line.kind != "annotation" else level
            elif line.kind == "column" and level:
                key = (line.table.casefold(), hierarchy.casefold(), level.casefold())
                found[key] = unquote(text[line.start:line.end].strip())
    return found


def model_names(model: Dict[str, Any]) -> Names:
    """The same from the format of extract_model.py, which does not have the hierarchies."""
    names: Names = {t["name"].casefold(): Table(t["name"], hierarchies=None) for t in model["tables"]}
    for kind in ("columns", "measures"):
        for item in model[kind]:
            table = names.setdefault(item["tableName"].casefold(), Table(item["tableName"], hierarchies=None))
            getattr(table, kind)[item["name"].casefold()] = item["name"]
    return names


def model_folder(report: Path) -> Optional[Path]:
    """The .SemanticModel folder that a .Report folder uses, if it is on this disk."""
    file = report / "definition.pbir"
    if not file.is_file():
        return None
    path = json.loads(file.read_text(encoding="utf-8-sig")).get("datasetReference", {}).get("byPath") or {}
    folder = (report / path["path"]).resolve() if path.get("path") else None
    return folder if folder and folder.is_dir() else None


# --- DAX ---------------------------------------------------------------------

TOKEN = re.compile(
    r"""(?P<text>"(?:[^"]|"")*")|(?P<comment>/\*.*?\*/|(?://|--)[^\r\n]*)|(?P<quoted>'(?:[^']|'')*')"""
    r"""|(?P<bracket>\[(?:[^\]]|\]\])*\])|(?P<word>[^\W\d]\w*(?:\.\w+)*)|(?P<space>\s+)|(?P<other>.)""", re.DOTALL)


class Name(NamedTuple):
    """A table or [name] in a DAX formula."""
    kind: str  # "table" or "field"
    name: str
    start: int
    end: int
    table: Optional[str] = None  # of a field: the table before it; None = no table given


@dataclass
class Dax:
    names: List[Name]
    literals: Set[str]  # texts, lower case
    variables: Set[str]  # lower case


def read_dax(text: str, tables: Set[str]) -> Dax:
    """`tables`: the lower-case names of all tables, to tell them from functions and keywords."""
    tokens = [t for t in TOKEN.finditer(text) if t.lastgroup != "comment"]
    result = Dax([], set(), set())
    solid = [t for t in tokens if t.lastgroup != "space"]
    for index, token in enumerate(solid):
        kind, value = token.lastgroup, token.group()
        before = solid[index - 1] if index else None
        after = solid[index + 1] if index + 1 < len(solid) else None
        if kind == "text":
            result.literals.add(value[1:-1].replace('""', '"').casefold())
        elif kind == "quoted":
            result.names.append(Name("table", unquote(value), token.start(), token.end()))
        elif kind == "word":
            if before and before.group().upper() == "VAR":
                result.variables.add(value.casefold())
            elif value.casefold() in tables and not (after and after.group() == "("):
                result.names.append(Name("table", value, token.start(), token.end()))
        elif kind == "bracket":
            table = None
            if before and before.lastgroup == "quoted":
                table = unquote(before.group())
            elif before and before.lastgroup == "word" and before.group().casefold() in tables:
                table = before.group()
            result.names.append(Name("field", value[1:-1].replace("]]", "]"), token.start(), token.end(), table))
    return result


def iter_dax(texts: Dict[Path, str]) -> Iterator[Tuple[Path, Formula, str]]:
    for path, text in texts.items():
        for formula in scan(text)[1]:
            if formula.language == DAX:
                yield path, formula, text[formula.start:formula.end]
