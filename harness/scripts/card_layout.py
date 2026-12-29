"""Where the sub-measures of a card stand: below the main number, or to its right (rule L16).

On the right, Power BI gives them half of the tile unless told otherwise. The main number gets just the width it needs
(`calloutSize`), the rows get the rest, and they only go there when that still shows whole rows.
Four or more tiles that are too many for one such line stand in two equal lines (rule L18).
"""
from __future__ import annotations

from math import ceil
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

BELOW, RIGHT = "below", "right"
# Fits the default font sizes: the main value with its name, then one row per period.
CARD_BASE_HEIGHT, CARD_ROW_HEIGHT = 96, 22
CARD_MARGINS = 20  # top and bottom margin of a tile
CARD_SIDES = 28  # left and right margin of a tile
CARD_SIDE_HEIGHT = 76  # the main value with its name and nothing below
TILE_GAP = 12
# Room for "1,234.5bn" and for the name above it. Widths of a character are shares of the font size.
VALUE_LENGTH, DIGIT, LETTER, CALLOUT_MARGIN = 10, 0.41, 0.5, 36
VALUE_FONT, LABEL_FONT = 24, 12  # pt, when nothing else is set
POWER_BI_SHARE = 50
# `orientation` of the tiles. Power BI takes only these numbers, and tiles only wrap to a next line in a grid.
GRID, HORIZONTAL = 0, 2
TWO_LINES_FROM = 4  # tiles
COMFORT, LOOSE = 1.1, 1.35  # width of a new tile, and from where on it is mostly empty, against what it needs


class Tile(NamedTuple):
    """The smallest space a main measure gets, and the most sub-measures one of them has."""
    width: float
    height: float
    rows: int
    callout: float = 0  # width that the main number and its name need
    share: float = POWER_BI_SHARE  # part of the tile that they get, in %


def callout_width(labels: Iterable[str], value_font: float = VALUE_FONT, label_font: float = LABEL_FONT) -> float:
    number = VALUE_LENGTH * DIGIT * value_font * 4 / 3
    return max([number, *(len(label) * LETTER * label_font * 4 / 3 for label in labels)]) + CALLOUT_MARGIN


def side_width(callout: float, row_width: float) -> float:
    """Width of a tile that holds the main number and whole rows next to it."""
    return CARD_SIDES + callout + row_width


def fitted(tile: Tile) -> Tile:
    """The same tile with just enough room for the main number."""
    return tile._replace(share=min(ceil(100 * tile.callout / max(tile.width - CARD_SIDES, 1)), 90))


def card_height(position: str, rows: int, lines: int = 1) -> int:
    """Height of a card with `lines` lines of tiles and `rows` sub-measures in each tile."""
    tile = (max(CARD_SIDE_HEIGHT, CARD_MARGINS + CARD_ROW_HEIGHT * rows) if position == RIGHT
            else CARD_BASE_HEIGHT + CARD_ROW_HEIGHT * rows)
    return lines * (tile + TILE_GAP) - TILE_GAP


def tile_need(position: str, callout: float, row_width: float) -> float:
    return side_width(callout, row_width) if position == RIGHT else CARD_SIDES + max(callout - CALLOUT_MARGIN, row_width)


def group_width(count: int, lines: int, tile: float) -> float:
    return ceil(count / lines) * (tile + TILE_GAP) - TILE_GAP


def two_equal_lines(count: int) -> bool:
    return count >= TWO_LINES_FROM and count % 2 == 0


def arrange(
    count: int, room: float, callout: float, row_width: float, position: Optional[str] = None, lines: Optional[int] = None,
) -> Tuple[str, int]:
    """Where the sub-measures go and in how many lines the tiles stand, with the least empty space (rule L18).

    `position` and `lines` are what the user asked for. Falls back to sub-measures below when nothing fits in `room`.
    """
    lines_allowed = [lines] if lines else [1, 2] if two_equal_lines(count) else [1]
    for way in [position] if position else [RIGHT, BELOW]:
        for number in lines_allowed:
            if group_width(count, number, tile_need(way, callout, row_width)) <= room:
                return way, number
    if position == RIGHT:
        return arrange(count, room, callout, row_width, BELOW, lines)
    return BELOW, lines_allowed[-1]


def side_problem(tile: Tile, row_width: float) -> str:
    """Why sub-measures on the right would be cut off; "" if they fit."""
    least = side_width(tile.callout, row_width)
    if tile.width < least:
        return f"each tile is {tile.width:.0f} px wide and needs at least {least:.0f} px"
    inner = tile.width - CARD_SIDES
    for name, room, need in (("the row text", inner * (1 - tile.share / 100), row_width),
                             ("the main number", inner * tile.share / 100, tile.callout)):
        if room < need - 1:
            return f"{name} only has {room:.0f} px and needs {need:.0f} px"
    needed = CARD_MARGINS + CARD_ROW_HEIGHT * tile.rows
    if tile.height < needed:
        return f"each tile is {tile.height:.0f} px high and needs at least {needed} px for {tile.rows} rows"
    return ""


def side_waste(tile: Tile, row_width: float) -> str:
    """Why a tile with its sub-measures on the right is mostly empty; "" if it is not."""
    need = side_width(tile.callout, row_width)
    if tile.width > LOOSE * need:
        return f"each tile is {tile.width:.0f} px wide, the content only needs about {need:.0f} px"
    if tile.share > LOOSE * fitted(tile).share:
        return f"the main number takes {tile.share:.0f}% of the tile and only needs {fitted(tile).share}%"
    return ""


def plain(objects: Dict[str, Any], name: str, prop: str) -> Any:
    """A setting of the whole card as text, without quotes or type letter; None if the card does not set it."""
    values = [item["properties"][prop].get("expr", {}).get("Literal", {}).get("Value") for item in objects.get(name, [])
              if prop in item.get("properties", {}) and item.get("selector") in (None, {"id": "default"})]
    return values[-1].strip("'").rstrip("DL") if values and values[-1] else None


def sub_position(objects: Dict[str, Any]) -> Any:
    return plain(objects, "referenceLabelLayout", "position")


def grid_of(objects: Dict[str, Any], count: int) -> Tuple[int, int]:
    """Columns and lines of `count` tiles."""
    count = max(count, 1)
    columns = min(int(float(plain(objects, "layout", "columnCount") or plain(objects, "layout", "maxTiles") or count)), count)
    columns = max(columns, 1)
    return columns, ceil(count / columns)


def group_problem(objects: Dict[str, Any], mains: List[str], room: float, labels: Iterable[str], row_width: float) -> str:
    """Why the tiles would stand better in two equal lines; "" if they are fine. `room`: width between the page margins."""
    count = len(mains)
    columns, _ = grid_of(objects, count)
    orientation = float(plain(objects, "layout", "orientation") or HORIZONTAL)
    if orientation == GRID:
        lines = ceil(count / columns)
        return f"{count} tiles in {lines} rows are uneven; add or remove a tile" if count % columns and lines > 1 else ""
    if orientation != HORIZONTAL:
        return ""
    tile = tile_of(objects, mains, 0, 0, labels)
    if tile.rows and arrange(count, room, tile.callout, row_width) == (RIGHT, 2):
        return f"{count} tiles in one row; better 2 equal rows of {count // 2} tiles with the sub-metrics on the right (build_card.py --sub-position right)"
    return ""


def tile_of(
    objects: Dict[str, Any], mains: List[str], width: float, height: float, labels: Iterable[str] = (),
) -> Tile:
    """`mains`: query references of the main measures; settings of removed ones stay in the file and do not count."""
    columns, lines = grid_of(objects, len(mains))
    gap = float(plain(objects, "layout", "cellPadding") or TILE_GAP)
    rows: Dict[str, set[str]] = {}
    for item in objects.get("referenceLabel", []):
        selector = item.get("selector") or {}
        if "value" in item.get("properties", {}) and selector.get("metadata") in mains:
            rows.setdefault(selector["metadata"], set()).add(selector.get("id", ""))
    return Tile((width - gap * (columns - 1)) / columns, (height - gap * (lines - 1)) / lines,
                max(map(len, rows.values()), default=0),
                callout_width(labels, float(plain(objects, "value", "fontSize") or VALUE_FONT),
                              float(plain(objects, "label", "fontSize") or LABEL_FONT)),
                float(plain(objects, "layout", "calloutSize") or POWER_BI_SHARE))
