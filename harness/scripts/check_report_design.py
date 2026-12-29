"""Check a Power BI report against design/DESIGN_RULES.md (read-only).

Usage: python harness/scripts/check_report_design.py <report.pbix | Name.Report>
Exit code: 0 = no errors, 1 = errors found, 2 = report cannot be read.
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from card_layout import RIGHT, Tile, group_problem, side_problem, side_waste, sub_position, tile_of  # noqa: E402
from fit_tables import measure_table  # noqa: E402
from header_rows import KINDS, SELECT_ALL, date_table, filter_inset, filter_kind, shows_all  # noqa: E402
from header_gap import header_and_body  # noqa: E402
from project_config import ConfigError, ProjectConfig, load_config  # noqa: E402
from project_config import DEFAULTS  # noqa: E402
from report_fonts import Text, literal_value, load_themes, panel_radius, theme_value, visual_texts  # noqa: E402
from sync_layout import FILTER_TYPES, MIN_PAGE_WIDTH, TABLES, TITLE_ROLES, corner_parts, corner_radius  # noqa: E402
from tab_order import rows_of  # noqa: E402

ERROR, WARN = "ERROR", "WARN"
MISALIGN_PX = 4
PAGE_MARGIN = 24
FONT_ROLES = {
    "filterLabel": "Filter label", "filterValue": "Filter value", "chartTitle": "Chart title",
    "chartSubtitle": "Chart subtitle", "cardLabel": "Metric name in cards", "cardValue": "Main number in cards",
    "chartText": "Text in charts", "tableText": "Text in tables", "cardText": "Small text in cards",
}
TOLERANCE_PX = 1

# Not data visuals that need a title: decoration, filters, navigation and KPI cards.
UNTITLED_TYPES = {
    "image", "shape", "basicShape", "textbox", "actionButton", "pageNavigator", "bookmarkNavigator",
    "slicer", "advancedSlicerVisual", "listSlicer", "textSlicer",
    "card", "cardVisual", "multiRowCard", "kpi",
}

CARD_TYPES = {"card", "cardVisual", "multiRowCard", "kpi"}


@dataclass
class Visual:
    type: str
    x: float
    y: float
    width: float
    height: float
    title: Optional[str]  # None = not set by the author; "" = blank
    title_shown: bool = True
    grouped: bool = False  # position is relative to the group
    hidden: bool = False
    has_alt_text: bool = True
    texts: List[Text] = field(default_factory=list)
    filter_field: str = ""
    fields: List[str] = field(default_factory=list)
    filter_kind: str = ""  # one of header_rows.KINDS
    # {(where, object, property): value} of the corners, from the visual itself or else the theme
    corners: Dict[Tuple[str, str, str], Any] = field(default_factory=dict)
    filter_objects: Dict[str, Any] = field(default_factory=dict)  # `objects` of a filter
    table_problem: str = ""  # fit_tables.Fit.problem
    side_tile: Optional[Tile] = None  # of a card with its sub-measures on the right
    tiles: Optional[Tuple[Dict[str, Any], List[str], List[str]]] = None  # of a card: objects, main measures, labels

    @property
    def is_chart(self) -> bool:
        return self.type not in UNTITLED_TYPES

    @property
    def label(self) -> str:
        return f'"{self.title}"' if self.title else f"{self.type} at ({self.x:.0f}, {self.y:.0f})"


@dataclass
class Page:
    name: str
    width: float
    height: float
    visuals: List[Visual] = field(default_factory=list)
    theme_radius: Any = None


def read_title(containers: Dict[str, Any]) -> Tuple[Optional[str], bool]:
    props: Dict[str, Any] = {}
    for item in containers.get("title", []):
        props.update(item.get("properties", {}))
    show = props.get("show", {}).get("expr", {}).get("Literal", {}).get("Value")
    text = props.get("text")
    title: Optional[str] = None
    if text is not None:
        literal = text.get("expr", {}).get("Literal", {}).get("Value")
        # A title bound to a measure has no literal text.
        title = "(dynamic title)" if literal is None else literal[1:-1].replace("''", "'").strip()
    return title, show != "false"


def has_alt_text(containers: Dict[str, Any]) -> bool:
    return any("altText" in item.get("properties", {}) for item in containers.get("general", []))


def filter_field(visual_type: str, projections: List[Dict[str, Any]]) -> str:
    return projections[0].get("queryRef", "") if visual_type in FILTER_TYPES and projections else ""


def read_corners(
    kind: str, objects: Dict[str, Any], containers: Dict[str, Any], themes: List[Dict[str, Any]]
) -> Dict[Tuple[str, str, str], Any]:
    found = {}
    for where, name, prop, _, _ in corner_parts(kind, corner_radius(ProjectConfig())):
        items = (objects if where == "objects" else containers).get(name, [])
        own = [literal_value(i["properties"][prop]) for i in items
               if prop in i.get("properties", {}) and i.get("selector") in (None, {"id": "default"})]
        found[where, name, prop] = own[-1] if own else theme_value(themes, kind, name, prop)
    return found


def wrong_corners(visual: Visual, radius: Dict[str, Optional[float]]) -> bool:
    shape = visual.corners.get(("objects", "shape", "tileShape"))
    return any((visual.corners[where, name, prop] or False) != (value or False)
               for where, name, prop, value, _ in corner_parts(visual.type, radius, shape)
               if (where, name, prop) in visual.corners)


def read_side_tile(
    kind: str, objects: Dict[str, Any], mains: List[str], width: float, height: float, themes: List[Dict[str, Any]],
    labels: Iterable[str] = (),
) -> Optional[Tile]:
    if kind != "cardVisual":
        return None
    tile = tile_of(objects, mains, width, height, labels)
    position = sub_position(objects) or theme_value(themes, kind, "referenceLabelLayout", "position")
    return tile if tile.rows and position == RIGHT else None


def load_pbix(path: Path) -> Tuple[str, List[Page]]:
    with zipfile.ZipFile(path) as archive:
        if "Report/Layout" not in archive.namelist():
            raise ValueError("this .pbix file uses the PBIR format; save it as .pbip and check the .Report folder")
        layout = json.loads(archive.read("Report/Layout").decode("utf-16-le").lstrip("\ufeff"))
        theme = json.loads(layout.get("config", "{}")).get("themeCollection", {})
        themes = load_themes(theme, archive.namelist(), archive.read)
    pages = []
    for section in layout["sections"]:
        if json.loads(section.get("config", "{}")).get("visibility") == 1:
            continue
        page = Page(section["displayName"], section["width"], section["height"], theme_radius=panel_radius(themes))
        for container in section["visualContainers"]:
            config = json.loads(container["config"])
            visual = config.get("singleVisual")
            if not visual:
                continue
            title, shown = read_title(visual.get("vcObjects", {}))
            page.visuals.append(Visual(
                visual["visualType"], container["x"], container["y"], container["width"], container["height"],
                title, shown, "parentGroupName" in config,
                visual.get("display", {}).get("mode") == "hidden",
                has_alt_text(visual.get("vcObjects", {})),
                list(visual_texts(
                    visual["visualType"], visual.get("objects", {}), visual.get("vcObjects", {}), themes)),
                filter_field(visual["visualType"], [p for role in visual.get("projections", {}).values() for p in role]),
                [p.get("queryRef", "") for role in visual.get("projections", {}).values() for p in role],
                filter_kind(visual["visualType"], visual.get("objects", {}), "") if visual["visualType"] in FILTER_TYPES else "",
                read_corners(visual["visualType"], visual.get("objects", {}), visual.get("vcObjects", {}), themes),
                visual.get("objects", {}) if visual["visualType"] in FILTER_TYPES else {},
                side_tile=read_side_tile(
                    visual["visualType"], visual.get("objects", {}),
                    [p.get("queryRef", "") for p in visual.get("projections", {}).get("Data", [])],
                    container["width"], container["height"], themes),
                tiles=(visual.get("objects", {}),
                       [p.get("queryRef", "") for p in visual.get("projections", {}).get("Data", [])], [])
                if visual["visualType"] == "cardVisual" else None,
            ))
        pages.append(page)
    return theme.get("customTheme", {}).get("name", ""), pages


def load_pbir(folder: Path) -> Tuple[str, List[Page]]:
    def read(path: Path) -> Dict[str, Any]:
        return json.loads(path.read_text(encoding="utf-8-sig"))

    definition = folder / "definition"
    if not (definition / "pages").is_dir():
        raise ValueError("definition/pages not found; the .Report folder must be in PBIR format")
    theme = read(definition / "report.json").get("themeCollection", {}) if (definition / "report.json").is_file() else {}
    files = [str(path) for path in folder.glob("StaticResources/**/*.json")]
    themes = load_themes(theme, files, lambda name: Path(name).read_bytes())
    pages = []
    for page_file in sorted((definition / "pages").glob("*/page.json")):
        data = read(page_file)
        if data.get("visibility") == "HiddenInViewMode":
            continue
        page = Page(data["displayName"], data["width"], data["height"], theme_radius=panel_radius(themes))
        for visual_file in sorted(page_file.parent.glob("visuals/*/visual.json")):
            container = read(visual_file)
            visual = container.get("visual")
            if not visual:
                continue
            pos = container["position"]
            title, shown = read_title(visual.get("visualContainerObjects", {}))
            values = visual.get("query", {}).get("queryState", {}).get("Data", {}).get("projections", [])
            mains = [p.get("queryRef", "") for p in values]
            labels = [p.get("displayName") or p.get("nativeQueryRef", "") for p in values]
            page.visuals.append(Visual(
                visual["visualType"], pos["x"], pos["y"], pos["width"], pos["height"],
                title, shown, "parentGroupName" in container, container.get("isHidden", False),
                has_alt_text(visual.get("visualContainerObjects", {})),
                list(visual_texts(
                    visual["visualType"], visual.get("objects", {}), visual.get("visualContainerObjects", {}), themes)),
                filter_field(visual["visualType"], [
                    p for state in visual.get("query", {}).get("queryState", {}).values()
                    for p in state.get("projections", [])]),
                [p.get("queryRef", "") for state in visual.get("query", {}).get("queryState", {}).values()
                 for p in state.get("projections", [])],
                filter_kind(visual["visualType"], visual.get("objects", {}), "") if visual["visualType"] in FILTER_TYPES else "",
                read_corners(
                    visual["visualType"], visual.get("objects", {}), visual.get("visualContainerObjects", {}), themes),
                visual.get("objects", {}) if visual["visualType"] in FILTER_TYPES else {},
                measure_table(visual, pos["width"]).problem if visual["visualType"] in TABLES else "",
                read_side_tile(
                    visual["visualType"], visual.get("objects", {}), mains, pos["width"], pos["height"], themes, labels),
                (visual.get("objects", {}), mains, labels) if visual["visualType"] == "cardVisual" else None,
            ))
        pages.append(page)
    return theme.get("customTheme", {}).get("name", ""), pages


def overlaps(a: Visual, b: Visual) -> bool:
    dx = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    dy = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    return dx > MISALIGN_PX and dy > MISALIGN_PX


def gap_between(a: Visual, b: Visual) -> Optional[float]:
    """Distance between two visuals side by side or one above the other; None if they are neither."""
    dx = max(a.x, b.x) - min(a.x + a.width, b.x + b.width)
    dy = max(a.y, b.y) - min(a.y + a.height, b.y + b.height)
    if overlaps(a, b) or (dx > -MISALIGN_PX and dy > -MISALIGN_PX):
        return None
    return max(dx, dy)


def check_page(page: Page, config: Optional[ProjectConfig] = None) -> List[Tuple[str, str, str]]:
    config = config or ProjectConfig()
    max_charts = config["maxChartsPerPage"]
    found: List[Tuple[str, str, str]] = []
    charts = [v for v in page.visuals if v.is_chart and not v.hidden]
    placed = [v for v in page.visuals if not v.hidden and not v.grouped]

    for v in charts:
        if not v.title_shown:
            found.append((ERROR, "T1", f"{v.label}: the title is off"))
        elif not v.title:
            found.append((ERROR, "T1", f"{v.label}: the chart has no title"))
        elif len(v.title.split()) < config["minTitleWords"] and v.title != "(dynamic title)":
            found.append((WARN, "T2", f"{v.label}: the title is too short; name the metric and the dimension"))
        if v.title and re.search(r"\b(\w+)\s+\1\b", v.title, re.IGNORECASE):
            found.append((ERROR, "T4", f"{v.label}: repeated word"))

    titles = Counter(v.title.casefold() for v in charts if v.title and v.title != "(dynamic title)")
    for title, count in titles.items():
        if count > 1:
            found.append((WARN, "T3", f'"{title}": {count} charts with the same title'))

    for v in placed:
        if (v.x < -TOLERANCE_PX or v.y < -TOLERANCE_PX
                or v.x + v.width > page.width + TOLERANCE_PX or v.y + v.height > page.height + TOLERANCE_PX):
            found.append((ERROR, "L1", f"{v.label}: reaches outside the page"))

    if page.width >= MIN_PAGE_WIDTH and abs(page.width - config["pageWidth"]) > TOLERANCE_PX:
        found.append((ERROR, "L5", f"the page is {page.width:g} px wide and has to be {config['pageWidth']:g} px"))

    for a, b in combinations([v for v in placed if v.is_chart or v.type in CARD_TYPES], 2):
        gap = gap_between(a, b)
        if gap is not None and gap < config["visualGap"] - TOLERANCE_PX:
            found.append((ERROR, "L6", f"{a.label} and {b.label}: {gap:.1f} px apart, at least {config['visualGap']:g} px needed"))

    header = header_and_body([(v.type, v.y, v.y + v.height) for v in placed])
    if page.width >= MIN_PAGE_WIDTH and header and header[1] - header[0] < config["headerGap"] - TOLERANCE_PX:
        found.append((ERROR, "L8", f"title and filters are {header[1] - header[0]:.0f} px above the content, "
                                   f"at least {config['headerGap']:g} px needed"))

    if page.width >= MIN_PAGE_WIDTH and header:
        found.extend(check_filter_order(page, [v for v in placed if v.filter_kind and v.y + v.height <= header[1] + 1], config))

    subtitles = sum(1 for v in charts if any(t.role == "chartSubtitle" for t in v.texts))
    if subtitles and not config["chartSubtitles"]:
        found.append((ERROR, "T5", f"{subtitles} charts have a subtitle switched on"))

    radius = corner_radius(config, page.theme_radius)
    corners = sum(1 for v in page.visuals if not v.hidden and wrong_corners(v, radius)
                  and not (len(v.fields) == 1 and v.fields[0] in config.update_measures()))
    if corners:
        found.append((ERROR, "L12", f"{corners} objects have corners that differ from the rule"))

    for v in charts:
        if v.table_problem == "open":
            found.append((WARN, "L14", f"{v.label}: a field is spread over columns, so it scrolls sideways once there is more data; "
                                       "move that field to the rows"))
        elif v.table_problem:
            found.append((ERROR, "L14", f"{v.label}: the columns are wider than the frame, so it scrolls sideways"))

    for v in page.visuals:
        if v.tiles and not v.hidden and not v.grouped:
            objects, mains, labels = v.tiles
            uneven = group_problem(objects, mains, page.width - 2 * PAGE_MARGIN, labels, config["cardRowWidth"])
            if uneven:
                found.append((WARN, "L18", f"{v.label}: {uneven}"))

    for v in page.visuals:
        if not v.side_tile or v.hidden:
            continue
        problem = side_problem(v.side_tile, config["cardRowWidth"])
        waste = "" if problem else side_waste(v.side_tile, config["cardRowWidth"])
        if waste:
            found.append((WARN, "L16", f"{v.label}: too much empty space, {waste}; "
                                       "narrow the card, add a tile or run build_card.py again"))
        if problem:
            found.append((ERROR, "L16", f"{v.label}: the sub-metrics on the right get cut off, {problem}; "
                                        "put them below again or widen the tile"))

    placed_charts = [v for v in placed if v.is_chart]
    for a, b in combinations(placed_charts, 2):
        if overlaps(a, b):
            found.append((WARN, "L2", f"{a.label} overlaps {b.label}"))
            continue
        for edge, name in (("x", "left edges"), ("y", "top edges")):
            gap = abs(getattr(a, edge) - getattr(b, edge))
            if TOLERANCE_PX <= gap <= MISALIGN_PX:
                found.append((WARN, "L3", f"{a.label} and {b.label}: {name} are {gap:.1f} px apart"))

    if len(charts) > max_charts:
        found.append((WARN, "L4", f"{len(charts)} charts on one page (at most {max_charts} recommended)"))
    silent = sum(1 for v in charts if not v.has_alt_text)
    if silent:
        found.append((WARN, "A1", f"{silent}/{len(charts)} charts have no alt text"))
    return sorted(found, key=lambda f: f[0] != ERROR)


def check_filter_order(page: Page, filters: List[Visual], config: ProjectConfig) -> List[Tuple[str, str, str]]:
    """Buttons, then dropdowns, then date filters up to the right margin."""
    dates = date_table(config).casefold()
    header = {**DEFAULTS["header"], **config["header"]}
    right, insets = page.width - header["x"], {**DEFAULTS["header"]["filterInset"], **header["filterInset"]}
    for row in rows_of(filters, lambda v: v.y, lambda v: v.height):
        row.sort(key=lambda v: v.x)
        kinds = ["date" if dates and v.filter_field.partition(".")[0].casefold() == dates else v.filter_kind for v in row]
        if kinds != sorted(kinds, key=KINDS.index):
            return [(ERROR, "L9", "filters in the wrong order: buttons first, then dropdowns, the date filter last")]
        sets = [v for v in row if v.type == "advancedSlicerVisual"]
        if any(not v.title or not v.title_shown for v in sets):
            return [(ERROR, "L11", "a button group has no label above it")]
        if any(b.x - a.x - a.width < 2 * config["visualGap"] - TOLERANCE_PX for a, b in zip(sets, sets[1:])):
            return [(ERROR, "L11", f"two button groups are too close, they need at least {2 * config['visualGap']:g} px")]
        if header["selectAllButton"] and not all(shows_all(v.filter_objects) for v in sets):
            return [(ERROR, "L15", "a button group does not show everything as selected when nothing is filtered")]
        if not header["selectAllButton"] and any(
                entry.get("selector") == SELECT_ALL for v in sets for entry in v.filter_objects.get("value", [])):
            return [(ERROR, "L15", "a button group needs two clicks to filter by one button; run header_rows.py again")]
        if max(v.y for v in row) - min(v.y for v in row) > TOLERANCE_PX:
            return [(ERROR, "L13", "the filters in a row do not share one top edge")]
        if any(v.type == "slicer" and v.title and v.title_shown for v in row):
            return [(ERROR, "L13", "the filter label is the title of the visual, so it does not line up with the box and leaves empty space; use the slicer header")]
        last = row[-1]
        edge = last.x + last.width - filter_inset(last.type, last.filter_objects, insets)[1]
        if kinds[-1] == "date" and abs(edge - right) > MISALIGN_PX:
            return [(ERROR, "L9", "the date filter is not at the right edge of the page")]
    return []


def split_update_lines(pages: List[Page], config: ProjectConfig) -> Tuple[List[Page], List[Tuple[str, str, str]]]:
    """The pages without their "data updated" lines, and findings about those lines."""
    measures = config.update_measures()
    rest, missing = [], []
    for page in pages:
        lines = [v for v in page.visuals if len(v.fields) == 1 and v.fields[0] in measures]
        others = [v for v in page.visuals if v not in lines]
        rest.append(Page(page.name, page.width, page.height, others))
        data = [v for v in others if not v.hidden and (v.is_chart or v.type in CARD_TYPES)]
        top = min((v.y for v in data if not v.grouped), default=page.height)
        shown = any(not v.hidden and v.y <= top + TOLERANCE_PX for v in lines)
        if page.width >= MIN_PAGE_WIDTH and data and not shown:
            missing.append(page.name)
    if not missing:
        return rest, []
    if not measures:
        return rest, [(WARN, "D1", "the data update line is not set up (updateLine in harness.json)")]
    return rest, [(ERROR, "D1", f"the data update line is missing at the top of the page: {', '.join(missing)}")]


def check_headers(pages: List[Page], config: ProjectConfig) -> List[Tuple[str, str, str]]:
    """First row: page title, and page navigation up to the right margin. Second row: the filters."""
    problems: Dict[str, List[str]] = {}
    header = {**DEFAULTS["header"], **config["header"]}
    margin, size = header["x"], {**DEFAULTS["fontSizes"], **config["fontSizes"]}["pageTitle"]
    for page in pages:
        shown = [v for v in page.visuals if not v.hidden and not v.grouped]
        top = min((v.y for v in shown if v.is_chart or v.type in CARD_TYPES), default=None)
        if page.width < MIN_PAGE_WIDTH or top is None:
            continue
        above = [v for v in shown if v.y < top]
        titles = [v for v in above if v.type == "textbox"]
        navigation = [v for v in above if v.type == "pageNavigator"]
        filters = [v for v in above if v.type in FILTER_TYPES]
        if not titles:
            problems.setdefault("the page title is missing in the first row", []).append(page.name)
        if len(pages) > 1 and not any(abs(v.x + v.width - page.width + margin) <= MISALIGN_PX for v in navigation):
            problems.setdefault("the page navigation is missing at the right of the first row", []).append(page.name)
        logos = [v for v in above if v.type == "image" and v.width < page.width / 3]
        middles = [v.y + v.height / 2 for v in navigation[:1]]
        middles += [v.y + v.height / 2 - header["logoOffset"].get("y", 0) for v in logos[:1]]
        middles += [v.y + 5 + 0.5 * size * 4 / 3 for v in titles[:1] if size]
        if middles and max(middles) - min(middles) > 2:
            problems.setdefault("logo, page title and page navigation are not on one line", []).append(page.name)
        first_row = max((v.y + v.height for v in titles[:1] + navigation), default=0)
        if any(v.y < first_row - TOLERANCE_PX for v in filters):
            problems.setdefault("the filters have to be in the second row", []).append(page.name)
    return [(ERROR, "L10", f"{problem}: {', '.join(names)}") for problem, names in problems.items()]


def check_consistency(pages: List[Page], config: Optional[ProjectConfig] = None) -> List[Tuple[str, str, str]]:
    """Differences in fonts and sizes, and filters that move or change size between pages."""
    config = config or ProjectConfig()
    wanted = {**DEFAULTS["fontSizes"], **config["fontSizes"]}
    fonts: Dict[bool, Counter[str]] = {True: Counter(), False: Counter()}
    found = []
    sizes: Dict[str, Counter[float]] = {}
    places: Dict[str, Counter[Tuple[int, ...]]] = {}
    for page in pages:
        for v in page.visuals:
            if v.hidden:
                continue
            for role, size in {(t.role, t.size) for t in v.texts if t.size}:
                sizes.setdefault(role, Counter())[size] += 1
            for is_title, font in {(t.role in TITLE_ROLES, t.font) for t in v.texts if t.font}:
                fonts[is_title][font] += 1
            if v.filter_field and not v.grouped and not v.hidden:
                places.setdefault(v.filter_field, Counter())[
                    (round(v.x), round(v.y), round(v.width), round(v.height))] += 1
    for role, counts in sizes.items():
        rule = wanted.get(role)
        # The most important card may have a larger number than the others.
        if len(counts) > (2 if role == "cardValue" else 1) or (rule and set(counts) != {rule}):
            used = ", ".join(f"{size:g}pt ({count})" for size, count in sorted(counts.items()))
            found.append((WARN, "F1", f"{FONT_ROLES[role]}: {used}" + (f"; the rule is {rule:g}pt" if rule else "")))
    content_font = config["fontFamily"]
    for is_title, name, rule in ((True, "Titles and labels", config["titleFontFamily"] or content_font),
                                 (False, "Numbers and content", content_font)):
        counts = fonts[is_title]
        if len(counts) > 1 or (rule and counts and set(counts) != {rule}):
            used = ", ".join(f"{font} ({count})" for font, count in counts.most_common())
            found.append((WARN, "F3", f"{name} use the font: {used}" + (f"; the rule is {rule}" if rule else "")))
    moved = [name for name, counts in places.items() if len(counts) > 1]
    if moved:
        found.append((WARN, "F2", f"filters differ in place or size between pages: {', '.join(moved)}"))
    return found


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    try:
        config = load_config()
        theme, pages = load_pbir(path) if path.is_dir() else load_pbix(path)
    except (OSError, ConfigError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Could not read the report {path}: {error}", file=sys.stderr)
        return 2

    pages, update_findings = split_update_lines(pages, config)
    totals: Counter[str] = Counter()
    print(f"Report:  {path.name}\nTheme:   {theme or '(no theme of its own)'}")
    for page in pages:
        findings = check_page(page, config)
        print(f"\n[{page.name}] {'ok' if not findings else ''}".rstrip())
        for level, code, message in findings:
            totals[level] += 1
            print(f"  {level:<5} {code}  {message}")
    shared = update_findings + check_headers(pages, config) + check_consistency(pages, config)
    if shared:
        print("\n[Between pages]")
    for level, code, message in shared:
        totals[level] += 1
        print(f"  {level:<5} {code}  {message}")
    print(f"\nTotal: {totals[ERROR]} errors, {totals[WARN]} warnings on {len(pages)} pages")
    return 1 if totals[ERROR] else 0


if __name__ == "__main__":
    sys.exit(main())
