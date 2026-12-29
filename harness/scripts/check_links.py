"""Find links in a report that lead nowhere, and parts that nothing uses (read-only).

  R1  a visual or filter in use refers to a table, column or measure the model does not have
  R2  a button, tooltip or drillthrough leads to a page or bookmark that is gone
  R3  a bookmark that a button uses opens a page or changes visuals that are gone
  S1  leftovers: old formatting or empty filters that still name a missing field. Nothing breaks
  S2  leftovers: bookmarks, interactions, groups or page order that name missing pages, visuals or fields
  U1  custom visuals that no page uses
  U2  hidden visuals that no bookmark shows again
  U3  formatting for fields that are no longer in the visual
  U4  pictures that nothing shows
  P1  tooltip or drillthrough pages that readers see among the other pages
  P2  the report opens on a hidden page
  P3  pages without anything on them
  P4  two visuals on a page that show the same thing
  P5  visuals with "Show items with no data": slow, and full of empty rows
R = ERROR, S and U = WARN. Nothing is changed or deleted.

Usage: python harness/scripts/check_links.py <report.pbix | Name.Report> [--model <model>] [--all]
--model: a .SemanticModel folder, a .pbix or a semantic_model.json. Default: the model of the report itself.
Exit code: 0 = no broken links, 1 = broken links, 2 = cannot be read.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_model import ERROR, WARN, Finding, print_finding  # noqa: E402
from read_pbix import load_model  # noqa: E402
from report_parts import Bookmark, Ref, ReportParts, VisualPart, field_refs, literal_text, load_parts, properties  # noqa: E402
from tmdl import Names, model_folder, model_names, names_in, read_folder  # noqa: E402

MESSAGES = {
    "R1": "uses a table, column or measure that is not in the model",
    "R2": "a button, tooltip or drillthrough leads to a page or bookmark that is gone",
    "R3": "a button uses this bookmark, but its page or visuals are gone",
    "S1": "leftovers that name a field that is gone (old formatting, empty filters); they cause no error",
    "S2": "leftovers that name a page, visual or field that is gone (bookmarks, interactions, groups, page order)",
    "U1": "custom visual that no page uses",
    "U2": "hidden visual that no bookmark shows again",
    "U3": "visual that keeps the formatting of a removed field",
    "U4": "picture that nothing uses",
    "P1": "tooltip or drillthrough page that is not hidden from the page tabs",
    "P2": "the report opens on a hidden page",
    "P3": "empty page",
    "P4": "two visuals on one page show the same content",
    "P5": "visual with Show items with no data switched on: slow, with many empty rows",
}
# Properties of a button or tooltip that hold the id of a page.
PAGE_LINKS = {"visualLink": ("navigationSection", "drillthroughSection"), "visualTooltip": ("section",)}


def missing(ref: Ref, names: Names, own: Set) -> str:
    """Why a field cannot be found; empty if it can."""
    table, name = names.get(ref.table.casefold()), ref.name.casefold()
    if ref.kind == "Measure" and (ref.table.lower(), ref.name.lower()) in own:
        return ""
    if table is None:
        return f"{ref}: there is no such table"
    if ref.kind == "Measure":
        if name in table.measures:
            return ""
        elsewhere = [t.name for t in names.values() if name in t.measures]
        return f"{ref}: the measure is in table {elsewhere[0]}" if elsewhere else f"{ref}: there is no such measure"
    if ref.kind == "Hierarchy":
        # Date hierarchies that Power BI makes itself have the name of another table or are not listed.
        return "" if table.hierarchies is None or name in table.hierarchies else f"{ref}: there is no such hierarchy"
    return "" if name in table.columns else f"{ref}: there is no such column"


def selector_fields(selector: Any) -> Iterator[str]:
    if isinstance(selector, dict) and isinstance(selector.get("metadata"), str):
        yield selector["metadata"]


def filter_active(item: Dict[str, Any]) -> bool:
    return bool(item.get("filter"))


def used_and_left(visual: VisualPart) -> tuple[List[Any], List[Any], Set[str]]:
    """What is in use, what is left over, and fields that only old formatting names."""
    used: List[Any] = [*visual.fields.values(), visual.sort]
    left: List[Any] = []
    old: Set[str] = set()
    for item in visual.filters:
        (used if filter_active(item) else left).append(item)
    for objects in (visual.objects, visual.containers):
        for entries in objects.values():
            for entry in entries:
                gone = [name for name in selector_fields(entry.get("selector")) if name not in visual.fields]
                old.update(gone)
                (left if gone else used).append(entry.get("properties"))
                # A selector for one value, such as the color of one group, does nothing once the field is gone.
                left.append(entry.get("selector"))
    return used, left, old


def shown_again(bookmarks: Iterable[Bookmark]) -> Set[str]:
    """Visuals and groups that some bookmark shows. A bookmark only names the hidden ones as hidden."""
    found: Set[str] = set()
    for bookmark in bookmarks:
        targets = bookmark.options.get("targetVisualNames") or []
        only = bookmark.options.get("applyOnlyToTargetVisuals")
        for section in bookmark.state.get("sections", {}).values():
            for kind in ("visualContainers", "visualContainerGroups"):
                for name, state in section.get(kind, {}).items():
                    mode = state.get("singleVisual", {}).get("display", {}).get("mode")
                    if not (mode == "hidden" or state.get("isHidden")) and (not only or name in targets):
                        found.add(name)
    return found


def check_links(parts: ReportParts, names: Optional[Names]) -> List[Finding]:
    found: Dict[str, Dict[str, None]] = {code: {} for code in MESSAGES}
    ids = {v.id for v in parts.visuals}
    bookmark_ids = {b.id for b in parts.bookmarks}
    bookmark_groups = {b.group for b in parts.bookmarks if b.group}

    def fields(code: str, place: str, nodes: Any) -> None:
        if names is not None:
            for ref in field_refs(nodes):
                problem = missing(ref, names, parts.own_measures)
                if problem:
                    found[code][f"{problem} ({place})"] = None

    for page, filters in parts.page_filters.items():
        place = f"{parts.pages[page]} / page filters" if page else "report filters"
        fields("R1", place, [f for f in filters if filter_active(f)])
        fields("S1", place, [f for f in filters if not filter_active(f)])
        fields("R1", place.replace("filters", "formatting"), parts.page_objects.get(page, {}))

    used_bookmarks: Set[str] = set()
    for visual in parts.visuals:
        place = parts.place(visual)
        used, left, old = used_and_left(visual)
        fields("R1", place, used)
        fields("S1", place, left)
        if old:
            found["U3"][f"{place}: {', '.join(sorted(old))}"] = None
        for kind, props in PAGE_LINKS.items():
            values = properties(visual.containers, kind)
            for prop in props:
                target = literal_text(values.get(prop))
                if target and target not in parts.pages:
                    found["R2"][f"{place}: page {target}"] = None
        link = properties(visual.containers, "visualLink")
        target = literal_text(link.get("bookmark"))
        if target and literal_text(link.get("type")) in (None, "Bookmark"):
            used_bookmarks.add(target)
            if target not in bookmark_ids:
                found["R2"][f"{place}: bookmark {target}"] = None
        if visual.type == "bookmarkNavigator":
            chosen = literal_text(properties(visual.objects, "bookmarks").get("bookmarkGroup"))
            if chosen and chosen not in bookmark_groups:
                found["R2"][f"{place}: bookmark group {chosen}"] = None
            used_bookmarks |= {b.id for b in parts.bookmarks if not chosen or b.group == chosen}
        if visual.group and visual.group not in ids:
            found["S2"][f"{place}: group {visual.group}"] = None

    for bookmark in parts.bookmarks:
        options, state = bookmark.options, bookmark.state
        problems = []
        page = state.get("activeSection")
        if page and page not in parts.pages and not options.get("suppressActiveSection"):
            problems.append("the page it opens is gone")
        targets = options.get("targetVisualNames") or []
        if options.get("applyOnlyToTargetVisuals") and targets and not ids & set(targets):
            problems.append("all visuals it changes are gone")
        elif page and page not in parts.pages and not problems:
            problems.append("the page saved in the bookmark is gone")
        gone = {v for s in state.get("sections", {}).values() for v in s.get("visualContainers", {})} | set(targets)
        label = f"bookmark {bookmark.name}"
        if problems:
            code = "R3" if bookmark.id in used_bookmarks else "S2"
            found[code][f"{label}: {'; '.join(problems)}"] = None
        elif gone - ids:
            found["S2"][f"{label}: {len(gone - ids)} visuals are gone"] = None
        if names is not None:
            lost = {str(r) for r in field_refs(state) if missing(r, names, parts.own_measures)}
            if lost:
                found["S2"][f"{label}: {', '.join(sorted(lost))}"] = None
    for page, pairs in parts.interactions.items():
        old_pairs = sum(1 for pair in pairs if not set(pair) <= ids)
        if old_pairs:
            found["S2"][f"{parts.pages[page]}: {old_pairs} interactions with visuals that are gone"] = None
    for page in parts.missing_order:
        found["S2"][f"page order: {page}"] = None

    types = {v.type for v in parts.visuals}
    found["U1"].update(dict.fromkeys(sorted(parts.custom_visuals - types)))
    visible_later = shown_again(parts.bookmarks)
    for visual in parts.visuals:
        if visual.hidden and visual.id not in visible_later:
            found["U2"][parts.place(visual)] = None
    text = json.dumps([parts.page_objects] + [[v.objects, v.containers] for v in parts.visuals])
    for image in sorted(parts.images):
        if json.dumps(image)[1:-1] not in text:
            found["U4"][image] = None
    check_pages(parts, found)
    return [(ERROR if code[0] == "R" else WARN, code, MESSAGES[code], list(items))
            for code, items in found.items() if items]


def check_pages(parts: ReportParts, found: Dict[str, Dict[str, None]]) -> None:
    for page, name in parts.pages.items():
        if parts.page_types.get(page) in ("Tooltip", "Drillthrough") and page not in parts.hidden_pages:
            found["P1"][name] = None
        if not any(v.page == page for v in parts.visuals):
            found["P3"][name] = None
    if parts.first_page in parts.hidden_pages:
        found["P2"][parts.pages.get(parts.first_page, parts.first_page)] = None
    seen: Dict[str, VisualPart] = {}
    for visual in parts.visuals:
        if visual.keeps_empty:
            found["P5"][parts.place(visual)] = None
        # Slicers and hidden visuals are often there twice on purpose, for bookmarks.
        if not visual.fields or visual.hidden or "slicer" in visual.type.lower():
            continue
        active = [f.get("filter") for f in visual.filters if filter_active(f)]
        key = json.dumps([visual.page, visual.type, sorted(visual.fields), active], sort_keys=True)
        if key in seen:
            found["P4"][f"{parts.place(seen[key])} and {visual.id[:8]}"] = None
        seen.setdefault(key, visual)


def load_names(report: Path, model: Optional[Path]) -> Optional[Names]:
    """None if the model is not here, for example with a live connection."""
    if model is None:
        model = model_folder(report) if report.is_dir() else report
    if model is None:
        return None
    if model.is_dir():
        return names_in(read_folder(model))
    data = load_model(model)
    return model_names(data) if data["tables"] else None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--all", action="store_true", help="List every item.")
    args = parser.parse_args()
    try:
        parts, names = load_parts(args.report), load_names(args.report, args.model)
    except (OSError, ValueError, KeyError) as error:
        print(f"Could not read {args.report}: {error}", file=sys.stderr)
        return 2
    findings = check_links(parts, names)
    print(f"[{args.report.name}] {len(parts.pages)} pages, {len(parts.visuals)} visuals, {len(parts.bookmarks)} bookmarks")
    if names is None:
        print("  Fields skipped: model not found (add --model)")
    for finding in findings:
        print_finding(finding, args.all)
    errors = sum(len(f[3]) for f in findings if f[0] == ERROR)
    print(f"Total: {errors} broken links" + ("" if findings else ", nothing unused"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
