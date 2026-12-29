"""Keep tables and matrices inside their frame, without a horizontal scroll bar (rule L14).

Usage: python harness/scripts/fit_tables.py <Name.Report> [--fill] [--apply]

A table whose columns are wider than its frame gets column widths that add up to the frame, and headers that wrap.
Tables that fit keep their settings; with --fill, columns that leave much of the frame empty get wider (rule L17),
but not so wide that the numbers drift apart, and never the companion columns of rule L7. A matrix with a field across its columns grows with the data, so it is only
reported: put that field on the rows, or show fewer values of it.
Widths of columns without a setting are estimated from the header and the font size; check a screenshot afterwards.
Without --apply it only lists the tables. With --apply the change also appears in the open Power BI Desktop
(setting `autoReload`).
Exit code: 0 = done or nothing to change, 1 = tables to change, 2 = cannot read the report.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup import Backup  # noqa: E402
from desktop_bridge import apply_changes  # noqa: E402
from pair_columns import TABLES, alignment, set_column  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from report_fonts import literal_value  # noqa: E402
from sync_layout import set_property  # noqa: E402

SCROLL_BAR = 20  # the vertical one, with its margin
CELL_PADDING = 12
CHARACTER = 0.47  # average width of a character, as a share of the font size
NUMBER = 80  # px; room for 8 digits
MIN_TEXT, TEXT = 90, 150  # a column of names
MOST_STRETCH = 1.8


class Column(NamedTuple):
    ref: str
    width: float  # as set, or else estimated
    least: float  # with a wrapped header


class Fit(NamedTuple):
    problem: str  # "", "wide" (can be fitted), "crowded" (too many columns) or "open" (a field across the columns)
    room: float
    columns: List[Column]


def setting(groups: Dict[str, Any], name: str, prop: str, column: Optional[str] = None) -> Any:
    selector = {"metadata": column} if column else None
    values = [literal_value(entry["properties"][prop]) for entry in groups.get(name, [])
              if prop in entry.get("properties", {}) and entry.get("selector") == selector]
    return values[-1] if values else None


def number_setting(groups: Dict[str, Any], name: str, prop: str, default: float, column: Optional[str] = None) -> float:
    value = setting(groups, name, prop, column)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def measure_table(visual: Dict[str, Any], width: float) -> Fit:
    objects, containers = visual.get("objects", {}), visual.get("visualContainerObjects", {})
    roles = visual.get("query", {}).get("queryState", {})
    fields = {role: [p for p in state.get("projections", []) if not p.get("hidden")] for role, state in roles.items()}
    room = width - SCROLL_BAR - sum(number_setting(containers, "padding", side, 5) for side in ("left", "right"))
    if fields.get("Columns"):
        return Fit("open", room, [])
    rows = fields.get("Rows", [])
    if setting(objects, "general", "layout") not in ("Tabular", "Outline"):
        rows = rows[:1]  # all levels share one column
    letter = CHARACTER * number_setting(objects, "columnHeaders", "fontSize", 10) * 4 / 3
    # Power BI uses the default width only for columns of a fixed width.
    fixed = setting(objects, "columnHeaders", "columnAdjustment") == "fixedWidth"
    default = number_setting(objects, "columnHeaders", "defaultColumnWidth", 0) if fixed else 0
    columns = []
    for item in rows + fields.get("Values", []):
        name = item.get("displayName") or item.get("nativeQueryRef") or item["queryRef"].split(".")[-1]
        text = "Column" in item.get("field", {})
        least = max(MIN_TEXT if text else NUMBER, max(map(len, name.split()), default=0) * letter + CELL_PADDING)
        natural = max(TEXT if text else NUMBER, len(name) * letter + CELL_PADDING)
        own = number_setting(objects, "columnWidth", "value", 0, item["queryRef"])
        columns.append(Column(item["queryRef"], own or default or natural, min(least, own) if own else least))
    if sum(c.width for c in columns) <= room:
        return Fit("", room, columns)
    return Fit("crowded" if sum(c.least for c in columns) > room else "wide", room, columns)


def fit_table(visual: Dict[str, Any], width: float) -> Fit:
    """Set the widths of a table that is too wide; returns what was found."""
    fit = measure_table(visual, width)
    if fit.problem != "wide":
        return fit
    # Every column gets its least width; what is left goes to the columns that want more, in proportion.
    least = sum(c.least for c in fit.columns)
    share = (fit.room - least) / sum(c.width - c.least for c in fit.columns)
    objects = visual.setdefault("objects", {})
    for column in fit.columns:
        value = int(column.least + share * (column.width - column.least))
        set_column(objects, "columnWidth", column.ref, {"value": value})
    set_property(objects, "columnHeaders", "wordWrap", True)
    return fit


def fill_table(visual: Dict[str, Any], width: float, limit: float, companion: float) -> float:
    """Widen the columns of a table that leaves more than `limit` of its frame empty.

    Returns the px that stay empty all the same, 0 if the table is full, or -1 if there was nothing to do.
    """
    fit = measure_table(visual, width)
    objects = visual.setdefault("objects", {})
    fixed = sum(c.width for c in fit.columns if c.width == companion)
    wider = [c for c in fit.columns if c.width != companion]
    total = sum(c.width for c in wider)
    measures = {p["queryRef"] for p in visual["query"]["queryState"].get("Values", {}).get("projections", [])
                if "Measure" in p.get("field", {})}
    if fit.problem or not wider or fixed + total >= (1 - limit) * fit.room:
        return -1
    stretch = min((fit.room - fixed) / total, MOST_STRETCH)
    for column in wider:
        set_column(objects, "columnWidth", column.ref, {"value": int(column.width * stretch)})
        # In a wide column a header on the left would stand far from its numbers.
        if column.ref in measures and setting(objects, "columnFormatting", "alignment", column.ref) is None:
            set_column(objects, "columnFormatting", column.ref, alignment(visual["visualType"], "Right"))
    # Otherwise Power BI goes back to widths that follow the content.
    set_property(objects, "columnHeaders", "autoSizeColumnWidth", False)
    spare = fit.room - fixed - total * stretch
    return spare if spare > limit * fit.room else 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--apply", action="store_true", help="Write the changes.")
    parser.add_argument("--fill", action="store_true", help="Also widen the columns of tables that are mostly empty.")
    args = parser.parse_args()
    try:
        config = load_config()
        backup = Backup("fit_tables", config, [args.report])
        files = sorted((args.report / "definition" / "pages").glob("*/visuals/*/visual.json"))
        if not files:
            raise ValueError("no visual found; a .Report folder in PBIR format is needed")
        total = 0
        for path in files:
            text = path.read_bytes().decode("utf-8-sig")
            container = json.loads(text)
            visual = container.get("visual", {})
            if visual.get("visualType") not in TABLES or container.get("isHidden"):
                continue
            fit = fit_table(visual, container["position"]["width"])
            spare = -1.0
            if args.fill and not fit.problem:
                spare = fill_table(visual, container["position"]["width"], config["maxEmptySpace"],
                                   config["companionColumnWidth"])
            if not fit.problem and spare < 0:
                continue
            page = json.loads((path.parents[2] / "page.json").read_text(encoding="utf-8-sig"))["displayName"]
            needed = sum(c.width for c in fit.columns)
            print(f"  {page} / {path.parent.name}: " + {
                "": "widen the columns to fill the frame" + (f"; {spare:.0f} px still left, narrow the frame" if spare else ""),
                "wide": f"needs about {needed:.0f} px, the frame has {fit.room:.0f} px; divide the column widths again",
                "crowded": f"too many columns for a frame of {fit.room:.0f} px; remove columns or widen the table",
                "open": "a field is spread over columns, so the table grows with the data; move that field to the rows",
            }[fit.problem])
            if fit.problem not in ("wide", ""):
                continue
            total += 1
            if args.apply:
                new = json.dumps(container, indent=2, ensure_ascii=False)
                backup.write(path, (new.replace("\n", "\r\n") if "\r\n" in text else new).encode("utf-8"))
    except (OSError, ConfigError, ValueError, KeyError) as error:
        print(f"Could not process the report: {error}", file=sys.stderr)
        return 2
    if not total:
        print("No table needs new column widths.")
        return 0
    if not args.apply:
        print(f"{total} tables need new column widths. Add --apply to write.")
        return 1
    print(f"Written: {total} tables.\n{backup.message()}")
    if config["autoReload"]:
        print(apply_changes(args.report)[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
