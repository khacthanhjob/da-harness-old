"""Show what is in a report in a few lines per page, instead of reading its files (read-only).

Usage: python harness/scripts/report_summary.py <report.pbix | Name.Report> [--page <page>] [--field <text>]
Every visual: id, type, left,top,width,height, title, fields, and whether it is hidden, filtered or leads somewhere.
--field: only visuals and filters that use a field with this text in its name, also in formatting and sorting.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_links import PAGE_LINKS, filter_active, used_and_left  # noqa: E402
from report_parts import ReportParts, VisualPart, field_refs, literal_text, load_parts, properties  # noqa: E402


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
        words.append(f"(nhóm {visual.group[:8]})")
    if visual.hidden:
        words.append("(đang ẩn)")
    filters = filter_text(visual.filters)
    if filters:
        words.append(f"(lọc: {filters})")
    for kind, names in PAGE_LINKS.items():
        for name in names:
            target = literal_text(properties(visual.containers, kind).get(name))
            if target:
                words.append(f"(tới trang {parts.pages.get(target, target)})")
    bookmark = literal_text(properties(visual.containers, "visualLink").get("bookmark"))
    if bookmark:
        words.append(f"(bookmark {next((b.name for b in parts.bookmarks if b.id == bookmark), bookmark)})")
    return "  ".join(words)


def uses(node: Any, text: str) -> bool:
    return any(text.casefold() in str(ref).casefold() for ref in field_refs(node))


def summary(parts: ReportParts, page: str = "", field: str = "") -> List[str]:
    pages = {k: n for k, n in parts.pages.items() if not page or n.casefold() == page.casefold()}
    if not pages:
        raise ValueError(f'không có trang "{page}". Các trang: {", ".join(parts.pages.values())}')
    lines = []
    whole = parts.page_filters.get("", [])
    if filter_text(whole) and (not field or uses(whole, field)):
        lines.append(f"Lọc cả báo cáo: {filter_text(whole)}")
    for key, name in pages.items():
        visuals = [v for v in parts.visuals if v.page == key and (not field or uses(used_and_left(v)[0], field))]
        filters = parts.page_filters.get(key, [])
        shown = filter_text(filters) if not field or uses([f for f in filters if filter_active(f)], field) else ""
        if field and not visuals and not shown:
            continue
        lines.append(f"\n## {name} ({len(visuals)} visual)" + (f"  lọc trang: {shown}" if shown else ""))
        lines += [f"  {line_of(v, parts)}" for v in sorted(visuals, key=lambda v: (v.box[1], v.box[0]))]
    if parts.bookmarks and not field:
        lines.append(f"\nBookmark: {', '.join(b.name for b in parts.bookmarks)}")
    return lines


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--page", default="")
    parser.add_argument("--field", default="")
    args = parser.parse_args()
    try:
        lines = summary(load_parts(args.report), args.page, args.field)
    except (OSError, ValueError, KeyError) as error:
        print(f"Không đọc được {args.report}: {error}", file=sys.stderr)
        return 2
    print("\n".join(lines).strip() or f"Không có gì dùng {args.field}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
