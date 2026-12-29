"""Let the Tab key and screen readers follow the reading order of a page: row by row, from left to right.

Usage: python harness/scripts/tab_order.py <Name.Report> [--page <page>] [--apply]
Without --apply nothing is written; exit code 1 = a page is not in order. Only a page that is not in order is changed.
Visuals taken out of the tab order in Power BI (a negative number) stay out. A visual that others lie on comes last.
build_card.py and update_line.py do this for the page they add something to.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup import Backup, write_file  # noqa: E402
from desktop_bridge import apply_changes  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402

Item = Dict[str, Any]  # the content of a visual.json
Items = List[Item]


def rows_of(items: List[Any], top: Any, height: Any) -> List[List[Any]]:
    """Items whose heights overlap by more than half stand in one row."""
    rows: List[List[Any]] = []
    for item in sorted(items, key=top):
        first = rows[-1][0] if rows else None
        if first is not None and top(first) + height(first) - top(item) > min(height(first), height(item)) / 2:
            rows[-1].append(item)
        else:
            rows.append([item])
    return rows


def left_out(item: Item) -> bool:
    return item["position"].get("tabOrder", 0) < 0


def is_behind(item: Item, others: Items) -> bool:
    """A picture or shape that other visuals lie on."""
    p = item["position"]
    return any(o is not item and p["x"] <= o["position"]["x"] and p["y"] <= o["position"]["y"]
               and p["x"] + p["width"] >= o["position"]["x"] + o["position"]["width"]
               and p["y"] + p["height"] >= o["position"]["y"] + o["position"]["height"]
               and p.get("z", 0) < o["position"].get("z", 0) for o in others)


def reading_order(items: Items) -> Items:
    behind = [i for i in items if is_behind(i, items)]
    rows = rows_of([i for i in items if i not in behind], lambda i: i["position"]["y"], lambda i: i["position"]["height"])
    ordered = [i for row in rows for i in sorted(row, key=lambda i: i["position"]["x"])]
    return ordered + sorted(behind, key=lambda i: (i["position"]["y"], i["position"]["x"]))


def problem_of(ordered: Items) -> str:
    """Why the Tab key does not follow this order; empty if it does."""
    numbers = [i["position"].get("tabOrder") for i in ordered]
    without = numbers.count(None)
    if without:
        return f"{without} visuals have no tab order"
    if len(set(numbers)) < len(numbers):
        return "some visuals share a tab order"
    return "" if numbers == sorted(numbers) else "the tab order differs from the reading order"


def order_items(items: Items) -> List[str]:
    """Number the visuals of one page. Returns what was wrong."""
    groups: Dict[str, Items] = {}
    for item in items:
        if not left_out(item):
            # Visuals in a group are numbered, and placed, within that group.
            groups.setdefault(item.get("parentGroupName", ""), []).append(item)
    problems = []
    for members in groups.values():
        ordered = reading_order(members)
        problem = problem_of(ordered)
        if problem:
            problems.append(problem)
            for number, item in enumerate(ordered):
                item["position"]["tabOrder"] = number
    return problems


def read_page(page_dir: Path) -> Dict[Path, Item]:
    return {path: json.loads(path.read_text(encoding="utf-8-sig"))
            for path in sorted(page_dir.glob("visuals/*/visual.json"))}


def order_page(page_dir: Path, backup: Optional[Backup] = None) -> bool:
    """Put one page in order and write it. Returns whether anything changed."""
    items = read_page(page_dir)
    before = {path: item["position"].get("tabOrder") for path, item in items.items()}
    order_items(list(items.values()))
    changed = [path for path, item in items.items() if item["position"].get("tabOrder") != before[path]]
    for path in changed:
        write_file(path, json.dumps(items[path], indent=2, ensure_ascii=False) + "\n", backup)
    return bool(changed)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--apply", action="store_true", help="Write the changes.")
    parser.add_argument("--page", help="Only this page.")
    args = parser.parse_args()
    total = 0
    try:
        config = load_config()
        backup = Backup("tab_order", config, [args.report])
        pages = [(path.parent, json.loads(path.read_text(encoding="utf-8-sig"))["displayName"])
                 for path in sorted((args.report / "definition" / "pages").glob("*/page.json"))]
        pages = [(d, name) for d, name in pages if not args.page or name.casefold() == args.page.casefold()]
        if not pages:
            raise ValueError("no page found; a .Report folder in PBIR format and an existing page name are needed")
        for page_dir, name in pages:
            problems = order_items(list(read_page(page_dir).values()))
            if problems:
                total += 1
                print(f"  {name}: {'; '.join(dict.fromkeys(problems))}")
                if args.apply:
                    order_page(page_dir, backup)
    except (OSError, ConfigError, ValueError, KeyError) as error:
        print(f"Could not set the tab order: {error}", file=sys.stderr)
        return 2
    if not total:
        print("The tab order already follows the reading order.")
        return 0
    if not args.apply:
        print(f"{total} pages need a new order. Add --apply to write.")
        return 1
    print(f"Written: {total} pages.\n{backup.message()}")
    if config["autoReload"]:
        print(apply_changes(args.report)[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
