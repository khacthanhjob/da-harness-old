"""Find charts and tables that leave much of their frame empty (rule L17, read-only).

Usage: python harness/scripts/check_empty_space.py <Name.Report> [--page <page>] [--images <folder>]

How full a visual is depends on the data, so this looks at pictures of the pages in the open Power BI Desktop. In every
frame, below the title, it measures the share of the width and of the height without content, and in line charts the
empty band between the lines and the axis. More than `maxEmptySpace` (default 0.25) is reported with what helps.
--images also keeps the pictures. Desktop stays behind the other windows.
Exit code: 0 = nothing found, 1 = visuals with too much empty space, 2 = could not look.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import zlib
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_report_design import UNTITLED_TYPES  # noqa: E402
from desktop_bridge import BridgeError, connect, report_folder  # noqa: E402
from pair_columns import TABLES  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from report_fonts import literal_value  # noqa: E402

LINE_CHARTS = {"lineChart", "areaChart"}
ROUND = {"pieChart", "donutChart", "gauge"}  # as wide as they are high: only the height counts
VIEW_MARGIN = 10  # px that Desktop keeps around the page
EDGE, TITLE, SCROLL_BAR = 6, 44, 24  # px of the page that are no content: border, title with its line, scroll bar
FAINT = 60  # gridlines and separators differ less than this from the background
RESERVE = 24  # px to keep below the content: a table without it gets a scroll bar
SAME_TWICE = 6  # a page is drawn when two pictures in a row are the same


class Image(NamedTuple):
    width: int
    height: int
    channels: int
    lines: List[bytes]

    def pixel(self, x: int, y: int) -> bytes:
        start = x * self.channels
        return self.lines[y][start:start + 3]


def read_png(data: bytes) -> Image:
    """8 bits per channel, RGB or RGBA, as Desktop writes it."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("the screenshot is not a PNG")
    position, packed, header = 8, bytearray(), b""
    while position < len(data):
        size, kind = int.from_bytes(data[position:position + 4], "big"), data[position + 4:position + 8]
        body = data[position + 8:position + 8 + size]
        if kind == b"IHDR":
            header = body
        elif kind == b"IDAT":
            packed += body
        position += size + 12
    width, height = int.from_bytes(header[:4], "big"), int.from_bytes(header[4:8], "big")
    if header[8] != 8 or header[9] not in (2, 6) or header[12]:
        raise ValueError("the screenshot has a PNG format that is not supported")
    channels = 4 if header[9] == 6 else 3
    raw, stride = zlib.decompress(bytes(packed)), width * channels
    lines, above = [], bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        way, line = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if way == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 255
        elif way == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, above))
        elif way == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + (left + above[i]) // 2) & 255
        elif way == 4:
            for i in range(stride):
                left, corner = (line[i - channels], above[i - channels]) if i >= channels else (0, 0)
                up = above[i]
                a, b, c = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
                line[i] = (line[i] + (left if a <= b and a <= c else up if b <= c else corner)) & 255
        lines.append(bytes(line))
        above = line
    return Image(width, height, channels, lines)


class Space(NamedTuple):
    """Empty shares of a frame, from 0 to 1."""
    across: float
    down: float
    band: float  # the highest strip without content between two parts with content


def measure(image: Image, box: Tuple[int, int, int, int]) -> Optional[Space]:
    """`box`: left, top, right, bottom in the picture. None if nothing is drawn there."""
    left, top, right, bottom = box
    background = Counter(image.pixel(x, y) for y in range(top, bottom, 3) for x in range(left, right, 3)).most_common(1)[0][0]
    # The labels of the value axis stand in the first part of the width: they do not fill the band.
    plot = left + (right - left) // 8
    first, last, filled, drawn = right, left, [], []
    for y in range(top, bottom):
        content = [x for x in range(left, right)
                   if (p := image.pixel(x, y)) != background and max(abs(a - b) for a, b in zip(p, background)) > FAINT]
        if content:
            first, last = min(first, content[0]), max(last, content[-1])
            filled.append(y)
            if content[-1] >= plot:
                drawn.append(y)
    if not filled:
        return None
    # A gridline is one or two px high: it does not fill the band.
    rows = set(drawn)
    solid = [y for y in drawn if any({n, n + 1, n + 2} <= rows for n in (y - 2, y - 1, y))]
    band = max((b - a - 1 for a, b in zip(solid, solid[1:])), default=0)
    width, height = right - left, bottom - top
    return Space(1 - (last - first + 1) / width, 1 - (filled[-1] - filled[0] + 1) / height, band / height)


def frame(position: Dict[str, float], page: Dict[str, Any], image: Image, table: bool) -> Optional[Tuple[int, int, int, int]]:
    """Where the content of a visual is in the picture; None if the picture does not show all of it."""
    scale = (image.width - 2 * VIEW_MARGIN) / page["width"]
    page_top = max(VIEW_MARGIN, (image.height - page["height"] * scale) / 2)
    x, y = position["x"], position["y"]
    box = (VIEW_MARGIN + (x + EDGE) * scale, page_top + (y + TITLE) * scale,
           VIEW_MARGIN + (x + position["width"] - (SCROLL_BAR if table else EDGE)) * scale,
           page_top + (y + position["height"] - EDGE) * scale)
    left, top, right, bottom = map(int, box)
    inside = 0 <= left < right <= image.width and 0 <= top < bottom <= image.height
    return (left, top, right, bottom) if inside else None


def advice(kind: str, position: Dict[str, float], space: Space, limit: float) -> List[str]:
    found = []
    if kind not in ROUND and space.across > limit:
        found.append(f"{space.across:.0%} of the width is empty, " + (
            "widen the columns (fit_tables.py --fill) or narrow the frame" if kind in TABLES else "narrow the frame or reduce the gap between the columns"))
    if space.down > limit:
        spare = max(space.down * (position["height"] - TITLE - EDGE) - RESERVE, 0)
        found.append(f"{space.down:.0%} of the height is empty, reduce the height by about {spare:.0f} px")
    if kind in LINE_CHARTS and space.band > limit:
        found.append(f"empty band of {space.band:.0%} of the height below the line, let the value axis choose its own start")
    return found


def title_of(visual: Dict[str, Any]) -> str:
    for item in visual.get("visualContainerObjects", {}).get("title", []):
        text = literal_value(item.get("properties", {}).get("text"))
        if isinstance(text, str) and text:
            return f'"{text}"'
    return visual["visualType"]


def picture(desktop: Any, page_id: str) -> bytes:
    """A picture of the finished page: right after a reload the first ones are half drawn."""
    before = b""
    for _ in range(SAME_TWICE):
        now = desktop.screenshot(page_id)
        if now == before:
            break
        before = now
        time.sleep(1)
    return now


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--page")
    parser.add_argument("--images", type=Path)
    args = parser.parse_args()
    report, total, seen = report_folder(args.report), 0, 0
    try:
        limit = load_config()["maxEmptySpace"]
        with connect(report) as desktop:
            for path in sorted(report.glob("definition/pages/*/page.json")):
                page = json.loads(path.read_text(encoding="utf-8-sig"))
                if args.page and page["displayName"].casefold() != args.page.casefold():
                    continue
                seen += 1
                data = picture(desktop, page["name"])
                if args.images:
                    args.images.mkdir(parents=True, exist_ok=True)
                    (args.images / f"{page['name']}.png").write_bytes(data)
                image = read_png(data)
                print(f"\n[{page['displayName']}]")
                for file in sorted(path.parent.glob("visuals/*/visual.json")):
                    item = json.loads(file.read_text(encoding="utf-8-sig"))
                    visual = item.get("visual", {})
                    kind = visual.get("visualType")
                    if not kind or kind in UNTITLED_TYPES or item.get("isHidden") or item.get("parentGroupName"):
                        continue
                    box = frame(item["position"], page, image, kind in TABLES)
                    space = measure(image, box) if box else None
                    if not space:
                        print(f"  SKIPPED  {title_of(visual)}: " + ("no data yet" if box else "outside the screenshot"))
                        continue
                    for text in advice(kind, item["position"], space, limit):
                        total += 1
                        print(f"  WARN L17  {title_of(visual)}: {text}")
        if not seen:
            raise ValueError("no page found")
    except (OSError, ValueError, KeyError, BridgeError, ConfigError) as error:
        print(f"Could not measure: {error}", file=sys.stderr)
        return 2
    print(f"\n{total} places with more than {limit:.0%} of the frame empty on {seen} pages")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
