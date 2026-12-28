"""Where the sub-measures of a card stand: below the main number, or to its right (rule L16).

On the right they get about half of the tile, so they only go there when that half still shows a whole row.
"""
from __future__ import annotations

from math import ceil
from typing import Any, Dict, List, NamedTuple

BELOW, RIGHT = "below", "right"
# Fits the default font sizes: the main value with its name, then one row per period.
CARD_BASE_HEIGHT, CARD_ROW_HEIGHT = 96, 22
CARD_MARGINS = 20  # top and bottom margin of a tile
TILE_GAP = 12


class Tile(NamedTuple):
    """The smallest space a main measure gets, and the most sub-measures one of them has."""
    width: float
    height: float
    rows: int


def card_height(position: str, rows: int) -> int:
    if position == RIGHT:
        return max(CARD_BASE_HEIGHT, CARD_MARGINS + CARD_ROW_HEIGHT * rows)
    return CARD_BASE_HEIGHT + CARD_ROW_HEIGHT * rows


def side_problem(tile: Tile, least_width: float) -> str:
    """Why sub-measures on the right would be cut off; "" if they fit."""
    if tile.width < least_width:
        return f"mỗi ô rộng {tile.width:.0f} px, cần ít nhất {least_width:g} px"
    needed = CARD_MARGINS + CARD_ROW_HEIGHT * tile.rows
    if tile.height < needed:
        return f"mỗi ô cao {tile.height:.0f} px, cần ít nhất {needed} px cho {tile.rows} dòng phụ"
    return ""


def plain(objects: Dict[str, Any], name: str, prop: str) -> Any:
    """A setting of the whole card as text, without quotes or type letter; None if the card does not set it."""
    values = [item["properties"][prop].get("expr", {}).get("Literal", {}).get("Value") for item in objects.get(name, [])
              if prop in item.get("properties", {}) and item.get("selector") in (None, {"id": "default"})]
    return values[-1].strip("'").rstrip("DL") if values and values[-1] else None


def sub_position(objects: Dict[str, Any]) -> Any:
    return plain(objects, "referenceLabelLayout", "position")


def tile_of(objects: Dict[str, Any], mains: List[str], width: float, height: float) -> Tile:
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
                max(map(len, rows.values()), default=0))
