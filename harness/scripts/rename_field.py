"""Rename a measure, column or table everywhere at once: the model, its formulas and the report.

Usage: python harness/scripts/rename_field.py <Name.Report> --rename <old> <new> [--rename <old> <new> ...]
                                              [--apply] [--discard-unsaved]
<old>: [Measure], Table[Column], Table[Hierarchy] or Table. <new>: only the new name.
  --rename "[Measure A]" "Measure B"   --rename "Table A[Column A]" "Column B"   --rename "Table A" "Table B"

Needs a .pbip project with a PBIR report and a TMDL model. Names are matched as a whole, never as a piece of text.
Without --apply nothing is written. Before anything is written, the result is checked for new broken links.
Not changed: titles and other text that people read, names in the data source, and harness.json (it is listed).
A formula in which a name can mean two things stops the run: write Table[Column] there first.
Other reports that use the same model are not changed.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup import Backup  # noqa: E402
from check_links import check_links  # noqa: E402
from check_model import ERROR  # noqa: E402
from desktop_bridge import UNSAVED, BridgeError, apply_changes, connect  # noqa: E402
from project_config import ConfigError, ProjectConfig, load_config  # noqa: E402
from report_parts import aliases_of, load_parts, source_table  # noqa: E402
from tmdl import (  # noqa: E402
    DAX, M, NAME, Names, definition_of, model_folder, names_in, quote, read_dax, read_folder,
    read_text, scan, unquote,
)

MEASURE, COLUMN, HIERARCHY, TABLE = "measure", "column", "hierarchy", "table"
Texts = Dict[Path, str]
Edit = Tuple[int, int, str]

# Properties of TMDL whose value is a name in the same table, or 'table'.name.
OWN_COLUMN = {"column", "sortByColumn", "groupByColumn", "primaryColumn", "associatedColumn"}
QUALIFIED = {"fromColumn", "toColumn", "baseColumn", "defaultColumn", "defaultHierarchy"}
PERSPECTIVE = {"perspectiveMeasure": MEASURE, "perspectiveColumn": COLUMN, "perspectiveHierarchy": HIERARCHY}


class Rename(NamedTuple):
    kind: str
    table: str  # the table the field is in, or the table itself
    old: str
    new: str

    def __str__(self) -> str:
        old = f"{self.table}[{self.old}]" if self.kind != TABLE else self.table
        return f"{self.kind} {old} -> {self.new}"


def same(a: Optional[str], b: str) -> bool:
    return a is not None and a.casefold() == b.casefold()


def find_rename(old: str, new: str, names: Names) -> Rename:
    """What the user means, checked against the model."""
    new = new.strip()
    match = re.fullmatch(r"\s*(?P<table>[^\[]*?)\s*\[(?P<field>.+)\]\s*", old)
    if not new or re.search(r"[\r\n\t]", new):
        raise ValueError("the new name is not valid")
    if not match:
        table = names.get(unquote(old.strip()).casefold())
        if not table:
            raise ValueError(f"there is no table {old}; write a measure as [{old}] and a column as Table[{old}]")
        if new.casefold() in names and not same(new, table.name):
            raise ValueError(f"there already is a table {new}")
        return Rename(TABLE, table.name, table.name, new)
    field, wanted = match["field"].casefold(), unquote(match["table"])
    if wanted and wanted.casefold() not in names:
        raise ValueError(f"there is no table {wanted}")
    tables = [names[wanted.casefold()]] if wanted else list(names.values())
    found = [(MEASURE, t, t.measures[field]) for t in tables if field in t.measures]
    if wanted:
        found += [(COLUMN, t, t.columns[field]) for t in tables if field in t.columns]
        found += [(HIERARCHY, t, t.hierarchies[field]) for t in tables if field in (t.hierarchies or {})]
    if not found:
        raise ValueError(f"there is no {old} in the model" + ("" if wanted else "; write a column as Table[Column]"))
    kind, table, name = found[0]
    if not same(new, name):
        taken = {**table.columns, **table.measures, **(table.hierarchies or {})}
        if new.casefold() in taken:
            raise ValueError(f"table {table.name} already has {taken[new.casefold()]}")
        if kind == MEASURE and any(new.casefold() in t.measures for t in names.values()):
            raise ValueError(f"there already is a measure {new}")
    return Rename(kind, table.name, name, new)


def replaced(text: str, edits: List[Edit]) -> str:
    for start, end, new in sorted(set(edits), reverse=True):
        text = text[:start] + new + text[end:]
    return text


# --- Model -------------------------------------------------------------------

def makes_column(text: str, name: str) -> bool:
    """Whether the formula makes a column with this name without writing it: [Date] of CALENDAR, [Value] of {...}."""
    if name == "date":
        return re.search(r"\bCALENDAR(?:AUTO)?\s*\(", text, re.IGNORECASE) is not None
    return re.fullmatch(r"value\d*", name) is not None and re.search(r"\bGENERATESERIES\b|\{", text, re.IGNORECASE) is not None


def dax_edits(text: str, rename: Rename, names: Names, table: str = "", makes_table: bool = False) -> List[Edit]:
    """Changes in one formula. `table`: the table it belongs to. Raises ValueError where a name can mean two things."""
    dax = read_dax(text, set(names))
    old = rename.old.casefold()
    edits: List[Edit] = []
    for name in dax.names:
        if rename.kind == TABLE:
            if name.kind == "table" and same(name.name, rename.old):
                if text[name.start] != "'" and old in dax.variables:
                    raise ValueError(f"{rename.old} is both a table and a variable")
                edits.append((name.start, name.end, "'" + rename.new.replace("'", "''") + "'"))
            continue
        if rename.kind == HIERARCHY or name.kind != "field" or not same(name.name, rename.old):
            continue
        new = (name.start, name.end, "[" + rename.new.replace("]", "]]") + "]")
        if name.table is not None:
            if same(name.table, rename.table):
                edits.append(new)
            elif rename.kind == MEASURE and old not in names[name.table.casefold()].columns:
                edits.append(new)  # a measure may be written with any table in front of it
            continue
        columns = [t.name for t in names.values() if old in t.columns]
        measures = [t.name for t in names.values() if old in t.measures]
        local = old in dax.literals or makes_column(text, old)
        if rename.kind == COLUMN and makes_table and same(table, rename.table) and columns == [rename.table]:
            continue  # a column made inside this formula: the one of the model does not exist yet
        if rename.kind == MEASURE and not local and not columns:
            edits.append(new)
        elif rename.kind == COLUMN and not local and not measures:
            if columns == [rename.table] or (same(table, rename.table) and not makes_table):
                edits.append(new)
            elif not (table and old in names[table.casefold()].columns and not makes_table):
                raise ValueError(f"[{name.name}] may be a column of {', '.join(columns)}; write it as Table[Column]")
        else:
            raise ValueError(f"[{name.name}] may be a measure, a column or a temporary column; write it as Table[Column] or rename the temporary column")
    return edits


def m_names(text: str, name: str) -> bool:
    """Whether a source query uses another query with this name."""
    bare = re.sub(r"//[^\r\n]*|/\*.*?\*/", " ", text, flags=re.DOTALL)
    quoted = {q[2:-1].replace('""', '"') for q in re.findall(r'#"(?:[^"]|"")*"', bare)}
    bare = re.sub(r'#?"(?:[^"]|"")*"', " ", bare)
    return name in quoted or re.search(rf"(?<![\w.\[]){re.escape(name)}(?![\w.\]])", bare) is not None


def binding_edits(text: str, rename: Rename) -> List[Edit]:
    """Names that Q&A keeps in a culture file."""
    edits = []
    for block in re.finditer(r'"Binding":\s*\{[^{}]*\}', text):
        entity = re.search(r'"ConceptualEntity":\s*("(?:[^"\\]|\\.)*")', block[0])
        prop = re.search(r'"(?:ConceptualProperty|Hierarchy)":\s*("(?:[^"\\]|\\.)*")', block[0])
        if not entity or not same(json.loads(entity[1]), rename.table):
            continue
        found = entity if rename.kind == TABLE else prop
        if found and same(json.loads(found[1]), rename.old):
            edits.append((block.start() + found.start(1), block.start() + found.end(1),
                          json.dumps(rename.new, ensure_ascii=False)))
    return edits


def rename_in_tmdl(text: str, rename: Rename, names: Names, culture: bool = False) -> str:
    lines, formulas = scan(text)
    edits: List[Edit] = binding_edits(text, rename) if culture else []
    in_table = [line for line in lines if same(line.table, rename.table)]
    if rename.kind == TABLE:
        edits += [(l.start, l.end, quote(rename.new)) for l in lines
                  if l.kind in ("table", "tablePermission", "perspectiveTable") and same(l.name, rename.old)]
    else:
        edits += [(l.start, l.end, quote(rename.new)) for l in in_table
                  if l.kind in (rename.kind, *(k for k, kind in PERSPECTIVE.items() if kind == rename.kind))
                  and l.name and same(l.name, rename.old)]
    for line in lines:
        if line.name:
            continue
        value = text[line.start:line.end].strip()
        if line.kind in QUALIFIED:
            match = re.fullmatch(rf"({NAME})\.({NAME})", value)
            if not match or not same(unquote(match[1]), rename.table):
                continue
            wanted = HIERARCHY if line.kind == "defaultHierarchy" else COLUMN
            if rename.kind == TABLE:
                edits.append((line.start, line.start + len(match[1]), quote(rename.new)))
            elif rename.kind == wanted and same(unquote(match[2]), rename.old):
                edits.append((line.start + match.start(2), line.start + match.end(2), quote(rename.new)))
        elif line.kind == "baseTable" and rename.kind == TABLE and same(unquote(value), rename.old):
            edits.append((line.start, line.start + len(value), quote(rename.new)))
        elif line.kind in OWN_COLUMN and rename.kind == COLUMN and same(line.table, rename.table) \
                and same(unquote(value), rename.old):
            edits.append((line.start, line.start + len(value), quote(rename.new)))
    for formula in formulas:
        body = text[formula.start:formula.end]
        if formula.language == DAX:
            try:
                found = dax_edits(body, rename, names, formula.table, formula.makes_table)
            except ValueError as error:
                raise ValueError(f"{formula.owner}: {error}") from error
            edits += [(formula.start + a, formula.start + b, new) for a, b, new in found]
        elif (formula.language == M and rename.kind == TABLE and not same(formula.table, rename.old)
              and m_names(body, rename.old)):
            raise ValueError(f"the source query of {formula.owner} uses the query {rename.old}; rename this table in Power Query")
    text = replaced(text, edits)
    return own_name(text, rename) if rename.kind == COLUMN else text


def own_name(text: str, rename: Rename) -> str:
    """A column of a calculated table takes its name from the formula, until this mark is gone."""
    column = re.compile(rf"^(?P<indent>[\t ]*)column (?P<name>{NAME})[^\r\n]*\r?\n(?:(?P=indent)[\t ]+[^\r\n]*(?:\r?\n|$)|[\t ]*\r?\n)*",
                        re.MULTILINE)
    table = re.search(rf"^\ufeff?table ({NAME})", text, re.MULTILINE)
    if not table or not same(unquote(table[1]), rename.table):
        return text
    for match in column.finditer(text):
        if same(unquote(match["name"]), rename.new):
            block = re.sub(r"^[\t ]*isNameInferred[^\r\n]*\r?\n", "", match[0], flags=re.MULTILINE)
            return text[:match.start()] + block + text[match.end():]
    return text


# --- Report ------------------------------------------------------------------

KINDS = {"Measure": (MEASURE, "Property"), "Column": (COLUMN, "Property"), "Hierarchy": (HIERARCHY, "Hierarchy")}


def new_query_ref(value: str, rename: Rename, names: Names) -> str:
    """'Table.Field', 'Sum(Table.Field)' and 'Table.Field.Variation...' with the new name."""
    match = re.fullmatch(r"(?P<open>[A-Za-z]+\()?(?P<body>.*?)(?P<close>\))?", value, re.DOTALL)
    if not match or bool(match["open"]) != bool(match["close"]):
        return value
    body = match["body"]
    tables = [t.name for t in names.values() if body.casefold().startswith(t.name.casefold() + ".")]
    table = max(tables, key=len, default="")
    if not same(table, rename.table):
        return value
    field = body[len(table) + 1:]
    if rename.kind == TABLE:
        body = f"{rename.new}.{field}"
    elif same(field, rename.old):
        body = f"{body[:len(table) + 1]}{rename.new}"
    elif field.casefold().startswith((rename.old + ".").casefold()) and (
            rename.kind == HIERARCHY or ".variation." in field.casefold()):
        body = f"{body[:len(table) + 1]}{rename.new}{field[len(rename.old):]}"
    else:
        return value
    return f"{match['open'] or ''}{body}{match['close'] or ''}"


def rename_in_json(node: Any, rename: Rename, names: Names, aliases: Optional[Dict[str, str]] = None,
                   keep_native: bool = False) -> None:
    """Change the references in a report file in place."""
    aliases = aliases or {}
    if isinstance(node, list):
        for item in node:
            rename_in_json(item, rename, names, aliases, keep_native)
        return
    if not isinstance(node, dict):
        return
    aliases = aliases_of(node, aliases)
    if "queryState" in node:
        # Calculations of the visual use the names inside the visual, so those stay.
        keep_native = "NativeVisualCalculation" in json.dumps(node)

    def is_field(item: Any, kind: str) -> bool:
        table, in_report = source_table(item.get("Expression"), aliases)
        return kind == rename.kind and same(table, rename.table) and not in_report

    if isinstance(node.get("field"), dict) and "queryRef" in node and not keep_native and rename.kind != TABLE:
        for key, (kind, prop) in KINDS.items():
            inner = node["field"].get(key)
            if isinstance(inner, dict) and is_field(inner, kind) and same(inner.get(prop), rename.old) \
                    and node.get("nativeQueryRef") == inner.get(prop):
                node["nativeQueryRef"] = rename.new
    for key, (kind, prop) in KINDS.items():
        inner = node.get(key)
        if isinstance(inner, dict) and isinstance(inner.get(prop), str) and is_field(inner, kind) \
                and same(inner[prop], rename.old):
            inner[prop] = rename.new
    variation = node.get("PropertyVariationSource")
    if isinstance(variation, dict) and is_field(variation, COLUMN) and same(variation.get("Property"), rename.old):
        variation["Property"] = rename.new
    for key in ("queryRef", "metadata"):
        if isinstance(node.get(key), str):
            node[key] = new_query_ref(node[key], rename, names)
    for value in node.values():
        rename_in_json(value, rename, names, aliases, keep_native)
    # Last, because the fields above are found by the old name of their table.
    if rename.kind == TABLE and same(node.get("Entity"), rename.old) and node.get("Schema") != "extension":
        node["Entity"] = rename.new


def rename_in_extensions(data: Dict[str, Any], rename: Rename, names: Names) -> None:
    """Measures defined in the report: their formulas, and the tables they are shown in."""
    for entity in data.get("entities", []):
        for measure in entity.get("measures", []):
            if isinstance(measure.get("expression"), str):
                try:
                    measure["expression"] = replaced(
                        measure["expression"], dax_edits(measure["expression"], rename, names, entity["name"]))
                except ValueError as error:
                    raise ValueError(f"measure {measure['name']} of the report: {error}") from error
            for reference in measure.get("references", {}).get("measures", []):
                if same(reference.get("entity"), rename.table) and reference.get("schema") != "extension":
                    if rename.kind == MEASURE and same(reference.get("name"), rename.old):
                        reference["name"] = rename.new
                    if rename.kind == TABLE:
                        reference["entity"] = rename.new
        if rename.kind == TABLE and same(entity.get("name"), rename.old):
            entity["name"] = rename.new


def json_like(text: str, change: Callable[[Any], None]) -> str:
    """Change a JSON file, keeping its line ends."""
    data = json.loads(text.lstrip("\ufeff"))
    before = json.dumps(data)
    change(data)
    if json.dumps(data) == before:
        return text
    new = json.dumps(data, indent=2, ensure_ascii=False)
    if text.endswith("\n"):
        new += "\n"
    return ("\ufeff" if text.startswith("\ufeff") else "") + (new.replace("\n", "\r\n") if "\r\n" in text else new)


# --- Project -----------------------------------------------------------------

@dataclass
class Project:
    report: Path
    model: Path  # .SemanticModel
    texts: Texts
    moved: Dict[Path, Path]  # new file -> the file it was


def load_project(report: Path) -> Project:
    model = model_folder(report)
    if not (report / "definition" / "pages").is_dir():
        raise ValueError("a .Report folder in PBIR format is needed")
    if not model:
        raise ValueError("the report does not use a model of the same project; a .pbip with a .SemanticModel folder is needed")
    files = [*definition_of(model).rglob("*.tmdl"), *(report / "definition").rglob("*.json")]
    layout = model / "diagramLayout.json"
    return Project(report, model, {p: read_text(p) for p in [*files, *([layout] if layout.is_file() else [])]}, {})


def rename_in_project(project: Project, rename: Rename) -> None:
    texts = project.texts
    names = names_in({p: t for p, t in texts.items() if p.suffix == ".tmdl"})
    for path in list(texts):
        if path.suffix == ".tmdl":
            texts[path] = rename_in_tmdl(texts[path], rename, names, path.parent.name == "cultures")
        elif path.name == "diagramLayout.json":
            if rename.kind == TABLE:
                texts[path] = json_like(texts[path], lambda data: rename_nodes(data, rename))
        elif path.name == "reportExtensions.json":
            texts[path] = json_like(texts[path], lambda data: rename_in_extensions(data, rename, names))
        else:
            texts[path] = json_like(texts[path], lambda data: rename_in_json(data, rename, names))
    if rename.kind == TABLE:
        # Desktop names the file after the table.
        for path in [p for p in texts if p.parent.name == "tables" and same(p.stem, rename.old)]:
            target = path.with_name(re.sub(r'[<>:"/\\|?*]', "_", rename.new) + ".tmdl")
            if target != path and target not in texts:
                texts[target] = texts.pop(path)
                project.moved[target] = project.moved.pop(path, path)


def rename_nodes(node: Any, rename: Rename) -> None:
    if isinstance(node, dict):
        if same(node.get("nodeIndex") if isinstance(node.get("nodeIndex"), str) else None, rename.old):
            node["nodeIndex"] = rename.new
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            rename_nodes(item, rename)


def broken(report: Path, model: Path) -> set:
    findings = check_links(load_parts(report), names_in(read_folder(model)))
    return {item for level, _, _, items in findings if level == ERROR for item in items}


def write_all(project: Project, original: Texts, write: Callable[[Path, bytes], None], delete: Callable[[Path], None]) -> int:
    changed = [p for p, t in project.texts.items() if original.get(p) != t]
    gone = [p for p in original if p not in project.texts]
    # On Windows, A.tmdl and a.tmdl are the same file: delete first.
    for path in gone:
        delete(path)
    for path in changed:
        write(path, project.texts[path].encode("utf-8"))
    return len(changed)


def new_problems(project: Project, original: Texts) -> List[str]:
    """Links that work now and would not after renaming, tried on a copy."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        report, model = root / "a.Report", root / "a.SemanticModel"
        shutil.copytree(project.report, report, ignore=shutil.ignore_patterns(".pbi", "StaticResources"))
        shutil.copytree(project.model, model, ignore=shutil.ignore_patterns(".pbi"))

        def copy_of(path: Path) -> Path:
            inside = path.is_relative_to(project.report)
            return (report if inside else model) / path.relative_to(project.report if inside else project.model)

        before = broken(report, model)
        write_all(project, original, lambda p, data: copy_of(p).write_bytes(data), lambda p: copy_of(p).unlink())
        after = broken(report, model)
    return sorted(after - before) if len(after) > len(before) else []


def config_places(config: ProjectConfig, renames: List[Rename]) -> List[str]:
    """Settings that name what was renamed."""
    path = config.root / "harness.json"
    if not path.is_file():
        return []
    found: List[str] = []

    def look(node: Any, where: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if any(r.kind != TABLE and same(key, r.old) for r in renames):
                    found.append(f"{where}{key}")
                look(value, f"{where}{key}.")
        elif isinstance(node, list):
            for value in node:
                look(value, where)
        elif isinstance(node, str):
            for r in renames:
                forms = {r.old, f"{r.table}.{r.old}", f"{r.table}[{r.old}]", f"'{r.table}'[{r.old}]"} if r.kind != TABLE \
                    else {r.old}
                starts = (f"{r.old}.", f"{r.old}[", f"'{r.old}'[") if r.kind == TABLE else ()
                if any(same(node, form) for form in forms) or node.casefold().startswith(tuple(s.casefold() for s in starts)):
                    found.append(f"{where.rstrip('.')}: {node}")

    look(json.loads(path.read_text(encoding="utf-8-sig")), "")
    return list(dict.fromkeys(found))


def has_unsaved(report: Path) -> bool:
    try:
        with connect(report) as desktop:
            return desktop.state().get("hasUnsavedChanges") is True
    except (OSError, BridgeError):
        return False  # not open


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--rename", nargs=2, action="append", required=True, metavar=("OLD", "NEW"))
    parser.add_argument("--apply", action="store_true", help="Write the changes.")
    parser.add_argument("--discard-unsaved", action="store_true",
                        help="Reload Power BI Desktop even if it has unsaved changes; they are lost.")
    args = parser.parse_args()
    try:
        config = load_config()
        project = load_project(args.report.resolve())
        original = dict(project.texts)
        renames = []
        for old, new in args.rename:
            names = names_in({p: t for p, t in project.texts.items() if p.suffix == ".tmdl"})
            rename = find_rename(old, new, names)
            if rename.old == rename.new:
                continue
            before = dict(project.texts)
            rename_in_project(project, rename)
            renames.append(rename)
            files = [p for p, t in project.texts.items() if before.get(p) != t]
            in_model = sum(1 for p in files if p.is_relative_to(project.model))
            print(f"  {rename}: {in_model} model files, {len(files) - in_model} report files")
        if not renames:
            print("The name stays the same.")
            return 0
        problems = new_problems(project, original)
        if problems:
            raise ValueError("renaming would break links, nothing written:\n  " + "\n  ".join(problems))
        for place in config_places(config, renames):
            print(f"  WARN update in harness.json: {place}")
        if not args.apply:
            print("Preview only, nothing written. Add --apply to write.")
            return 0
        if not args.discard_unsaved and config["autoReload"] and has_unsaved(args.report):
            print(UNSAVED, file=sys.stderr)
            return 1
        backup = Backup("rename_field", config, [project.report, project.model])
        count = write_all(project, original, backup.write, backup.delete)
        print(f"Written: {count} files.\n{backup.message()}")
        if config["autoReload"]:
            print(apply_changes(args.report, model=True, discard_unsaved=args.discard_unsaved)[1])
    except (OSError, ConfigError, ValueError, KeyError) as error:
        print(f"Could not rename: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
