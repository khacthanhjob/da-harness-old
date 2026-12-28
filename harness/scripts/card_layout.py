"""Where the sub-measures of a card stand: below the main number, or to its right (rule L16).

On the right, Power BI gives them half of the tile unless told otherwise. The main number gets just the width it needs
(`calloutSize`), the rows get the rest, and they only go there when that still shows whole rows.
"""
from __future__ import annotations

from math import ceil
from typing import Any, Dict, Iterable, List, NamedTuple

BELOW, RIGHT = "below", "right"
# Fits the default font sizes: the main value with its name, then one row per period.
CARD_BASE_HEIGHT, CARD_ROW_HEIGHT = 96, 22
CARD_MARGINS = 20  # top and bottom margin of a tile
CARD_SIDES = 28  # left and right margin of a tile
CARD_SIDE_HEIGHT = 76  # the main value with its name and nothing below
TILE_GAP = 12
# Room for "1,234.5 tỷ" and for the name above it. Widths of a character are shares of the font size.
VALUE_LENGTH, DIGIT, LETTER, CALLOUT_MARGIN = 10, 0.41, 0.5, 36
VALUE_FONT, LABEL_FONT = 24, 12  # pt, when nothing else is set
POWER_BI_SHARE = 50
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


def card_height(position: str, rows: int) -> int:
    if position == RIGHT:
        return max(CARD_SIDE_HEIGHT, CARD_MARGINS + CARD_ROW_HEIGHT * rows)
    return CARD_BASE_HEIGHT + CARD_ROW_HEIGHT * rows


def side_problem(tile: Tile, row_width: float) -> str:
    """Why sub-measures on the right would be cut off; "" if they fit."""
    least = side_width(tile.callout, row_width)
    if tile.width < least:
        return f"mỗi ô rộng {tile.width:.0f} px, cần ít nhất {least:.0f} px"
    inner = tile.width - CARD_SIDES
    for name, room, need in (("dòng phụ", inner * (1 - tile.share / 100), row_width),
                             ("số chính", inner * tile.share / 100, tile.callout)):
        if room < need - 1:
            return f"{name} chỉ có {room:.0f} px, cần {need:.0f} px"
    needed = CARD_MARGINS + CARD_ROW_HEIGHT * tile.rows
    if tile.height < needed:
        return f"mỗi ô cao {tile.height:.0f} px, cần ít nhất {needed} px cho {tile.rows} dòng phụ"
    return ""


def side_waste(tile: Tile, row_width: float) -> str:
    """Why a tile with its sub-measures on the right is mostly empty; "" if it is not."""
    need = side_width(tile.callout, row_width)
    if tile.width > LOOSE * need:
        return f"mỗi ô rộng {tile.width:.0f} px, nội dung chỉ cần khoảng {need:.0f} px"
    if tile.share > LOOSE * fitted(tile).share:
        return f"số chính chiếm {tile.share:.0f}% ô, chỉ cần {fitted(tile).share}%"
    return ""


def plain(objects: Dict[str, Any], name: str, prop: str) -> Any:
    """A setting of the whole card as text, without quotes or type letter; None if the card does not set it."""
    values = [item["properties"][prop].get("expr", {}).get("Literal", {}).get("Value") for item in objects.get(name, [])
              if prop in item.get("properties", {}) and item.get("selector") in (None, {"id": "default"})]
    return values[-1].strip("'").rstrip("DL") if values and values[-1] else None


def sub_position(objects: Dict[str, Any]) -> Any:
    return plain(objects, "referenceLabelLayout", "position")


def tile_of(
    objects: Dict[str, Any], mains: List[str], width: float, height: float, labels: Iterable[str] = (),
) -> Tile:
    """`mains`: query references of the main measures; settings of removed ones stay in the file and do not count."""
    count = max(len(mains), 1)
    columns = min(int(float(plain(objects, "layout", "columnCount") or plain(objects, "layout", "maxTiles") or count)), count)
    columns = max(columns, 1)
    lines = ceil(count / columns)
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
