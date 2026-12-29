"""Say in plain words what changed in a report and its model: pages, visuals, fields, filters, measures (read-only).

Usage: python harness/scripts/what_changed.py <Name.Report> [--since <commit | backup id | latest>] [--all]
Default: since the last commit; for a report outside git, since the latest backup.
backup.py diff shows the same line by line.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from old_state import LATEST, is_committed, old_report  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from report_parts import ReportParts, VisualPart, field_refs, load_parts  # noqa: E402
from tmdl import model_folder, read_folder, scan  # noqa: E402

SHOWN = 40
BLOCKS = {"table", "measure", "column", "hierarchy", "partition", "expression", "function", "calculationItem", "role", "relationship"}
KIND_NAMES = {"table": "bảng", "column": "cột", "partition": "nguồn dữ liệu của bảng", "relationship": "quan hệ"}


def visual_changes(old: VisualPart, new: VisualPart) -> List[str]:
    found = []
    if old.type != new.type:
        found.append(f"đổi loại {old.type} -> {new.type}")
    if old.page != new.page:
        found.append("chuyển trang")
    if old.box != new.box:
        found.append("đổi vị trí hoặc kích thước")
    if old.hidden != new.hidden:
        found.append("ẩn đi" if new.hidden else "hiện ra")
    added, gone = [f for f in new.fields if f not in old.fields], [f for f in old.fields if f not in new.fields]
    if added:
        found.append(f"thêm trường {', '.join(added)}")
    if gone:
        found.append(f"bỏ trường {', '.join(gone)}")
    if not added and not gone and (list(old.fields) != list(new.fields) or old.fields != new.fields):
        found.append("đổi thứ tự hoặc cách tính trường")
    if old.sort != new.sort:
        found.append("đổi sắp xếp")
    if old.filters != new.filters:
        found.append("đổi bộ lọc")
    if (old.objects, old.containers) != (new.objects, new.containers):
        found.append("đổi định dạng")
    if old.z != new.z:
        found.append("đổi lớp trên dưới")
    return found


def report_changes(old: ReportParts, new: ReportParts) -> List[str]:
    found = []
    for page, name in new.pages.items():
        if page not in old.pages:
            found.append(f"+ trang {name}")
        elif old.pages[page] != name:
            found.append(f"~ trang {old.pages[page]} đổi tên thành {name}")
    found += [f"- trang {name}" for page, name in old.pages.items() if page not in new.pages]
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
            place = new.pages.get(page) or old.pages.get(page, page) if page else "cả báo cáo"
            found.append(f"~ bộ lọc {place}: {', '.join(fields)}")
    for page, name in new.pages.items():
        if page in old.pages:
            if sorted(old.interactions.get(page, [])) != sorted(new.interactions.get(page, [])):
                found.append(f"~ {name}: đổi tương tác giữa các visual")
            if old.page_objects.get(page) != new.page_objects.get(page):
                found.append(f"~ {name}: đổi định dạng trang")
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


def changes(old: Path, new: Path) -> List[str]:
    """Both are .Report folders."""
    found = report_changes(load_parts(old), load_parts(new))
    models = model_folder(old), model_folder(new)
    return found + (model_changes(models[0], models[1]) if models[0] and models[1] else [])


def print_changes(found: List[str], show_all: bool = False) -> None:
    for line in found if show_all else found[:SHOWN]:
        print(f"  {line}")
    if not show_all and len(found) > SHOWN:
        print(f"  ... và {len(found) - SHOWN} thay đổi nữa")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--since")
    parser.add_argument("--all", action="store_true", help="List every change.")
    args = parser.parse_args()
    try:
        config = load_config()
        since = args.since or ("HEAD" if is_committed(args.report) else LATEST)
        with old_report(args.report, since, config) as old:
            found = changes(old, args.report)
    except (OSError, ConfigError, ValueError, KeyError) as error:
        print(f"Không so sánh được: {error}", file=sys.stderr)
        return 2
    print(f"Thay đổi so với {since}: {len(found)}")
    print_changes(found, args.all)
    return 0


if __name__ == "__main__":
    sys.exit(main())
