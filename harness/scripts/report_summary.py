"""Show what is in a report in a few lines per page, instead of reading its files (read-only).

Usage: python harness/scripts/report_summary.py <report.pbix | Name.Report> [<another> ...] [--page <page>] [--field <text>]
       python harness/scripts/report_summary.py <Name.Report> [<another report of the same model> ...] --unused-columns
Every visual: id, type, left,top,width,height, title, fields, and whether it is hidden, filtered or leads somewhere.
--field also lists the measures, columns and relationships of the model that use it.
--field: only visuals and filters that use a field with this text in its name, also in formatting and sorting.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_links import PAGE_LINKS, filter_active, used_and_left  # noqa: E402
from report_parts import ReportParts, VisualPart, field_refs, literal_text, load_parts, properties  # noqa: E402
from tmdl import NAME, iter_dax, level_columns, model_folder, names_in, read_dax, read_folder, scan, unquote  # noqa: E402


def filter_text(filters: List[Any]) -> str:
    return ", ".join(dict.fromkeys(str(r) for f in filters if filter_active(f) for r in field_refs(f)))


def text_of(visual: VisualPart) -> str:
    """The title, or the text of a text box."""
    title = literal_text(properties(visual.containers, "title").get("text"))
    if title:
        return title
    paragraphs = properties(visual.objects, "general").get("paragraphs") or []
    runs = [r.get("value") for p in paragraphs if isinstance(p, dict) for r in p.get("textRuns", [])]
    return "".join(r for r in runs if isinstance(r, str)).strip()


def line_of(visual: VisualPart, parts: ReportParts) -> str:
    left, top, right, bottom = visual.box
    words = [f"{visual.id[:8]}  {visual.type:<22} {left:.0f},{top:.0f} {right - left:.0f}x{bottom - top:.0f}"]
    if text_of(visual):
        words.append(f'"{text_of(visual)[:80]}"')
    if visual.fields:
        words.append("; ".join(visual.fields))
    if visual.group:
        words.append(f"(group {visual.group[:8]})")
    if visual.hidden:
        words.append("(hidden)")
    filters = filter_text(visual.filters)
    if filters:
        words.append(f"(filters: {filters})")
    for kind, names in PAGE_LINKS.items():
        for name in names:
            target = literal_text(properties(visual.containers, kind).get(name))
            if target:
                words.append(f"(to page {parts.pages.get(target, target)})")
    bookmark = literal_text(properties(visual.containers, "visualLink").get("bookmark"))
    if bookmark:
        words.append(f"(bookmark {next((b.name for b in parts.bookmarks if b.id == bookmark), bookmark)})")
    return "  ".join(words)


def uses(node: Any, text: str) -> bool:
    return any(text.casefold() in str(ref).casefold() for ref in field_refs(node))


def summary(parts: ReportParts, page: str = "", field: str = "") -> List[str]:
    pages = {k: n for k, n in parts.pages.items() if not page or n.casefold() == page.casefold()}
    if not pages:
        raise ValueError(f'there is no page "{page}". Pages: {", ".join(parts.pages.values())}')
    lines = []
    whole = parts.page_filters.get("", [])
    if filter_text(whole) and (not field or uses(whole, field)):
        lines.append(f"Report filters: {filter_text(whole)}")
    for key, name in pages.items():
        visuals = [v for v in parts.visuals if v.page == key and (not field or uses(used_and_left(v)[0], field))]
        filters = parts.page_filters.get(key, [])
        shown = filter_text(filters) if not field or uses([f for f in filters if filter_active(f)], field) else ""
        if field and not visuals and not shown:
            continue
        lines.append(f"\n## {name} ({len(visuals)} visuals)" + (f"  page filters: {shown}" if shown else ""))
        lines += [f"  {line_of(v, parts)}" for v in sorted(visuals, key=lambda v: (v.box[1], v.box[0]))]
    if parts.bookmarks and not field:
        lines.append(f"\nBookmark: {', '.join(b.name for b in parts.bookmarks)}")
    return lines


def used_in_model(model: Path, field: str) -> List[str]:
    """What in the model names a table, column or measure with this text."""
    texts = read_folder(model)
    names = names_in(texts)
    found = []
    for _, formula, text in iter_dax(texts):
        hits = {n.name for n in read_dax(text, set(names)).names if field.casefold() in n.name.casefold()}
        if hits:
            found.append(f"{formula.owner}: {', '.join(sorted(hits))}")
    for text in texts.values():
        ends: List[str] = []
        for line in scan(text)[0]:
            value = text[line.start:line.end].strip()
            if line.kind == "sortByColumn" and field.casefold() in value.casefold():
                found.append(f"sort order in table {line.table}: {value}")
            if line.kind in ("fromColumn", "toColumn"):
                ends.append(value)
                if len(ends) == 2:
                    if any(field.casefold() in end.casefold() for end in ends):
                        found.append(f"relationship {ends[0]} - {ends[1]}")
                    ends = []
    return list(dict.fromkeys(found))


def unused_columns(reports: List[ReportParts], model: Path) -> List[str]:
    """Columns that no report, formula, relationship, hierarchy or sort order uses."""
    texts = read_folder(model)
    names = names_in(texts)
    used: Set[Tuple[str, str]] = set()  # table and column, lower case
    anywhere: Set[str] = set()  # used by name only, so in any table
    for parts in reports:
        nodes = [node for v in parts.visuals for node in used_and_left(v)[0]] + list(parts.page_filters.values())
        nodes += [b.state for b in parts.bookmarks]
        used |= {(r.table.casefold(), r.name.casefold()) for r in field_refs(nodes)}
        anywhere |= {r.name.casefold() for r in field_refs(nodes) if r.kind == "Hierarchy"}
    levels = level_columns(texts)
    used |= {(table, column.casefold()) for (table, _, _), column in levels.items()}
    for _, formula, text in iter_dax(texts):
        dax = read_dax(text, set(names))
        anywhere |= dax.literals
        for name in dax.names:
            if name.kind == "field" and name.table:
                used.add((name.table.casefold(), name.name.casefold()))
            elif name.kind == "field":
                anywhere.add(name.name.casefold())
    for text in texts.values():
        for line in scan(text)[0]:
            value = text[line.start:line.end].strip()
            if line.kind == "sortByColumn":
                used.add((line.table.casefold(), unquote(value).casefold()))
            elif line.kind in ("fromColumn", "toColumn"):
                match = re.fullmatch(rf"(?P<table>{NAME})\.(?P<column>.+)", value)
                if match:
                    used.add((unquote(match["table"]).casefold(), unquote(match["column"]).casefold()))
    return [f"{t.name}[{c}]" for t in names.values() for key, c in t.columns.items()
            if (t.name.casefold(), key) not in used and key not in anywhere
            and not t.name.startswith(("LocalDateTable_", "DateTableTemplate_"))]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--page", default="")
    parser.add_argument("--field", default="")
    parser.add_argument("--unused-columns", action="store_true", help="List columns that nothing uses.")
    args = parser.parse_args()
    parts, report = [], args.reports[0]
    try:
        for report in args.reports:
            parts.append(load_parts(report))
            if args.unused_columns:
                continue
            lines = summary(parts[-1], args.page, args.field)
            if len(args.reports) > 1:
                print(f"\n# {report.name}")
            print("\n".join(lines).strip() or f"Nothing uses {args.field}")
        model = model_folder(args.reports[0]) if args.field and args.reports[0].is_dir() else None
        for index, line in enumerate(used_in_model(model, args.field) if model else []):
            print(("\n## Trong model\n" if not index else "") + f"  {line}")
        if args.unused_columns:
            report = args.reports[0]
            model = model_folder(report)
            if not model:
                raise ValueError("the .SemanticModel folder of the report was not found")
            found = unused_columns(parts, model)
            print("\n".join(f"  {name}" for name in found))
            print(f"{len(found)} columns seem unused. Other reports on the same model or Power Query steps may still need them.")
    except (OSError, ValueError, KeyError) as error:
        print(f"Could not read {report}: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
