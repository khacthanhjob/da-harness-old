"""Say in plain words what changed in a report and its model: pages, visuals, fields, filters, measures (read-only).

Usage: python harness/scripts/what_changed.py <Name.Report> [--since <commit | backup id | latest>] [--all]
       python harness/scripts/what_changed.py <Name.Report> --live [--instance <window>]
--live: is the model that is open in Power BI Desktop the one in the files? Compares measures and calculated columns.
Default: since the last commit; for a report outside git, since the latest backup.
backup.py diff shows the same line by line.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_model import normalized  # noqa: E402
from old_state import LATEST, is_committed, old_report  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from report_parts import ReportParts, VisualPart, field_refs, load_parts  # noqa: E402
from tmdl import iter_dax, model_folder, read_folder, scan  # noqa: E402

SHOWN = 40
BLOCKS = {"table", "measure", "column", "hierarchy", "partition", "expression", "function", "calculationItem", "role", "relationship"}
KIND_NAMES = {"partition": "data source of table"}


def visual_changes(old: VisualPart, new: VisualPart) -> List[str]:
    found = []
    if old.type != new.type:
        found.append(f"type {old.type} -> {new.type}")
    if old.page != new.page:
        found.append("moved to another page")
    if old.box != new.box:
        found.append("new position or size")
    if old.hidden != new.hidden:
        found.append("now hidden" if new.hidden else "now shown")
    added, gone = [f for f in new.fields if f not in old.fields], [f for f in old.fields if f not in new.fields]
    if added:
        found.append(f"added field {', '.join(added)}")
    if gone:
        found.append(f"removed field {', '.join(gone)}")
    if not added and not gone and (list(old.fields) != list(new.fields) or old.fields != new.fields):
        found.append("new order or aggregation of fields")
    if old.sort != new.sort:
        found.append("new sorting")
    if old.filters != new.filters:
        found.append("new filters")
    if (old.objects, old.containers) != (new.objects, new.containers):
        found.append("new formatting")
    if old.z != new.z:
        found.append("new layer order")
    return found


def report_changes(old: ReportParts, new: ReportParts) -> List[str]:
    found = []
    for page, name in new.pages.items():
        if page not in old.pages:
            found.append(f"+ page {name}")
        elif old.pages[page] != name:
            found.append(f"~ page {old.pages[page]} renamed to {name}")
    found += [f"- page {name}" for page, name in old.pages.items() if page not in new.pages]
    before, after = ({(v.page, v.id): v for v in parts.visuals} for parts in (old, new))
    for key, visual in after.items():
        if key not in before:
            fields = f": {', '.join(visual.fields)}" if visual.fields else ""
            found.append(f"+ {new.place(visual)}{fields}")
        else:
            changes = visual_changes(before[key], visual)
            if changes:
                found.append(f"~ {new.place(visual)}: {'; '.join(changes)}")
    found += [f"- {old.place(visual)}" for key, visual in before.items() if key not in after]
    for page in {**old.page_filters, **new.page_filters}:
        if old.page_filters.get(page, []) != new.page_filters.get(page, []):
            fields = sorted({str(r) for r in field_refs([old.page_filters.get(page), new.page_filters.get(page)])})
            place = new.pages.get(page) or old.pages.get(page, page) if page else "whole report"
            found.append(f"~ filters of {place}: {', '.join(fields)}")
    for page, name in new.pages.items():
        if page in old.pages:
            if sorted(old.interactions.get(page, [])) != sorted(new.interactions.get(page, [])):
                found.append(f"~ {name}: new interactions between visuals")
            if old.page_objects.get(page) != new.page_objects.get(page):
                found.append(f"~ {name}: new page formatting")
    marks: Tuple[Dict[str, Any], ...] = tuple({b.id: b for b in parts.bookmarks} for parts in (old, new))
    found += [f"+ bookmark {b.name}" for i, b in marks[1].items() if i not in marks[0]]
    found += [f"- bookmark {b.name}" for i, b in marks[0].items() if i not in marks[1]]
    found += [f"~ bookmark {b.name}" for i, b in marks[1].items() if i in marks[0] and b != marks[0][i]]
    return found


def model_blocks(folder: Path) -> Dict[Tuple[str, str, str], str]:
    """(kind, table, name) -> text, without the ids that Power BI writes itself."""
    found = {}
    for path, text in read_folder(folder).items():
        if path.parent.name == "cultures":
            continue
        starts = [(line, text.rfind("\n", 0, line.start) + 1) for line in scan(text)[0]
                  if line.name and line.kind in BLOCKS and not line.is_ref]
        for (line, start), end in zip(starts, [s for _, s in starts[1:]] + [len(text)]):
            body = re.sub(r"(?m)^\s*(?:lineageTag|annotation PBI_\w+).*$", "", text[start:end])
            body = re.sub(r"(?m)^\s*///.*$", "", body)  # the description of the next object ends up in this one
            found[line.kind, line.table, line.name] = re.sub(r"\s*\n\s*", "\n", body).strip()
    return found


def model_changes(old: Path, new: Path) -> List[str]:
    before, after = model_blocks(old), model_blocks(new)

    def label(key: Tuple[str, str, str]) -> str:
        kind, table, name = key
        place = f"{table}[{name}]" if table and kind != "partition" else table or name
        return f"{KIND_NAMES.get(kind, kind)} {place}"

    found = [f"+ {label(k)}" for k in after if k not in before]
    found += [f"- {label(k)}" for k in before if k not in after]
    return found + [f"~ {label(k)}" for k in after if k in before and after[k] != before[k]]


def formulas(folder: Path) -> Dict[Tuple[str, str], str]:
    """Kind and name of measures, name and table of calculated columns -> formula without spaces and comments."""
    found = {}
    for _, formula, text in iter_dax(read_folder(folder)):
        kind, _, name = formula.owner.partition(" ")
        if kind in ("measure", "column"):
            found[formula.owner, "" if kind == "measure" else formula.table] = normalized(text)
    return found


def live_changes(live: Path, files: Path) -> List[str]:
    opened, saved = formulas(live), formulas(files)
    found = [("only in the files", key) for key in saved.keys() - opened.keys()]
    found += [("only in Power BI Desktop", key) for key in opened.keys() - saved.keys()]
    found += [("different formula", key) for key in saved.keys() & opened.keys() if saved[key] != opened[key]]
    return sorted(f"{what}: {owner}{f' ({table})' if table else ''}" for what, (owner, table) in found)


def export_live(target: Path, window: str) -> None:
    from extract_model import connect_to_model
    from pbi_mcp_client import PowerBIMCPClient

    with PowerBIMCPClient(readonly=True) as client:
        connect_to_model(client, target_name=window, wait_seconds=15)
        client.call_tool("database_operations", {"request": {"operation": "ExportToTmdlFolder", "tmdlFolderPath": str(target)}})
    if not any(target.rglob("*.tmdl")):
        raise ValueError("Power BI Desktop could not export the model")


def changes(old: Path, new: Path) -> List[str]:
    """Both are .Report folders."""
    found = report_changes(load_parts(old), load_parts(new))
    models = model_folder(old), model_folder(new)
    return found + (model_changes(models[0], models[1]) if models[0] and models[1] else [])


def print_changes(found: List[str], show_all: bool = False) -> None:
    for line in found if show_all else found[:SHOWN]:
        print(f"  {line}")
    if not show_all and len(found) > SHOWN:
        print(f"  ... and {len(found) - SHOWN} more changes")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--since")
    parser.add_argument("--all", action="store_true", help="List every change.")
    parser.add_argument("--live", action="store_true", help="Compare with the model open in Power BI Desktop.")
    parser.add_argument("--instance", help="With --live: window name (default: reportName).")
    args = parser.parse_args()
    try:
        config = load_config()
        if args.live:
            model = model_folder(args.report)
            if not model:
                raise ValueError("the .SemanticModel folder of the report was not found")
            with tempfile.TemporaryDirectory() as folder:
                export_live(Path(folder), args.instance or config["reportName"])
                found = live_changes(Path(folder), model)
            print(f"Differences between the files and Power BI Desktop: {len(found)}")
            print_changes(found, args.all)
            return 1 if found else 0
        since = args.since or ("HEAD" if is_committed(args.report) else LATEST)
        with old_report(args.report, since, config) as old:
            found = changes(old, args.report)
    except (OSError, ConfigError, ValueError, KeyError, RuntimeError) as error:
        print(f"Could not compare: {error}", file=sys.stderr)
        return 2
    print(f"Changes since {since}: {len(found)}")
    print_changes(found, args.all)
    return 0


if __name__ == "__main__":
    sys.exit(main())
