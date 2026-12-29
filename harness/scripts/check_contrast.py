"""Check that text stands out enough from what is behind it, by the WCAG contrast ratio (read-only).

Usage: python harness/scripts/check_contrast.py <report.pbix | Name.Report> [--page <page>] [--all]

Text needs a ratio of 4.5, large text (18 pt, or 14 pt in bold) 3. Colors come from the visual, else from the theme,
and for colors that follow the data from every color code in the rule or measure. Nothing is changed.
What cannot be known is counted and listed with --all: text on a picture, data labels on top of bars, unknown colors.
Exit code: 0 = all pairs that could be checked are fine, 1 = some are too weak, 2 = cannot be read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from itertools import product
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_model import SHOWN  # noqa: E402
from read_pbix import load_model  # noqa: E402
from report_fonts import HIDDEN_BY_DEFAULT, literal_value, load_themes, report_themes, theme_value  # noqa: E402
from report_parts import ReportParts, VisualPart, load_parts, parsed, properties  # noqa: E402
from report_refs import read_layout  # noqa: E402
from sync_layout import AXIS_CHARTS, has_chart_title  # noqa: E402
from tmdl import iter_dax, model_folder, read_folder  # noqa: E402

NORMAL, LARGE = 4.5, 3.0
Rgb = Tuple[float, float, float]
Colors = Set[Rgb]  # every color a part can have; empty = not known
WHITE: Rgb = (255, 255, 255)
HEX = re.compile(r"#[0-9a-fA-F]{6}(?![0-9a-fA-F])")
UNKNOWN: Dict[str, Any] = {}  # a setting that is there but says no color
SEE_THROUGH = 50  # % from which what is behind counts instead


class Part(NamedTuple):
    """Text of a visual: where its color, size and own background are set."""
    label: str
    name: str
    color: str = "fontColor"
    size: str = "fontSize"
    bold: str = "bold"
    back: Tuple[str, str] = ("", "")  # (object, property); "" = the background of the visual
    text_class: str = "label"


CARD = ("fillCustom", "fillColor")
CHART_PARTS = [
    Part("axis", "categoryAxis", "labelColor"), Part("value axis", "valueAxis", "labelColor"),
    Part("legend", "legend", "labelColor"), Part("data labels", "labels", "color", back=("labels", "backgroundColor")),
]
TABLE_PARTS = [
    Part("column headers", "columnHeaders", back=("columnHeaders", "backColor")),
    Part("row headers", "rowHeaders", back=("rowHeaders", "backColor")),
    Part("cells", "values", "fontColorPrimary", back=("values", "backColorPrimary")),
    Part("cells in alternate rows", "values", "fontColorSecondary", back=("values", "backColorSecondary")),
    Part("colored cells", "values", "fontColor", back=("values", "backColor")),
    Part("total row", "total", back=("total", "backColor")),
]
BUTTON_PARTS = [Part("button text", "text", back=("fill", "fillColor"))]
PARTS: Dict[str, List[Part]] = {
    **{kind: CHART_PARTS for kind in (*AXIS_CHARTS, "scatterChart")},
    **{kind: CHART_PARTS[2:] for kind in ("pieChart", "donutChart", "treemap")},
    "tableEx": [p for p in TABLE_PARTS if p.name != "rowHeaders"],
    "pivotTable": [p for p in TABLE_PARTS if p.name != "total"],
    "cardVisual": [
        Part("main number", "value", back=CARD, text_class="callout"), Part("metric name", "label", back=CARD),
        Part("row title", "referenceLabelTitle", "titleFontColor", "titleFontSize", "titleBold", CARD),
        Part("row value", "referenceLabelValue", "valueFontColor", "valueFontSize", "valueBold", CARD),
        Part("row change", "referenceLabelDetail", "detailFontColor", "detailFontSize", "detailBold", CARD),
    ],
    "card": [Part("main number", "labels", "color", text_class="callout"), Part("metric name", "categoryLabels", "color")],
    "multiRowCard": [Part("number", "dataLabels", "color"), Part("metric name", "categoryLabels", "color")],
    "slicer": [Part("filter label", "header", back=("header", "background"), size="textSize"),
               Part("filter value", "items", back=("items", "background"), size="textSize")],
    "advancedSlicerVisual": [Part("button text", "value", back=CARD)],
    "pageNavigator": BUTTON_PARTS, "bookmarkNavigator": BUTTON_PARTS, "actionButton": BUTTON_PARTS,
}
STATES = {"selected": "selected", "hover": "hovered", "press": "pressed"}


class Pair(NamedTuple):
    place: str
    ratio: Optional[float]  # None = could not be checked
    needed: float
    detail: str


# --- Colors ------------------------------------------------------------------

def rgb(code: str) -> Rgb:
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def hex_of(color: Rgb) -> str:
    return "#" + "".join(f"{round(c):02X}" for c in color)


def luminance(color: Rgb) -> float:
    parts = [c / 255 for c in color]
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a: Rgb, b: Rgb) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def tint(color: Rgb, percent: float) -> Rgb:
    """Lighter (0.6 = 60%) or darker (-0.25 = 25%), as in the color picker."""
    return tuple(c + (255 - c) * percent if percent > 0 else c * (1 + percent) for c in color)  # type: ignore[return-value]


def blend(front: Rgb, behind: Rgb, transparency: float) -> Rgb:
    return tuple(f + (b - f) * transparency / 100 for f, b in zip(front, behind))  # type: ignore[return-value]


class Palette:
    """Colors of a report by theme, and by the measures that give them."""

    def __init__(self, themes: List[Dict[str, Any]], formulas: Dict[str, str]) -> None:
        self.themes, self.formulas = themes, formulas

    def named(self, name: str) -> Optional[Rgb]:
        value = next((t[name] for t in self.themes if isinstance(t.get(name), str)), None)
        return rgb(value) if value and HEX.fullmatch(value) else None

    def by_id(self, number: int) -> Optional[Rgb]:
        """0 = background, 1 = foreground, then the data colors."""
        if number < 2:
            return self.named(("background", "foreground")[number]) or (WHITE, (37.0, 36.0, 35.0))[number]
        colors = next((t["dataColors"] for t in self.themes if t.get("dataColors")), [])
        return rgb(colors[(number - 2) % len(colors)]) if colors and HEX.fullmatch(colors[(number - 2) % len(colors)]) else None

    def text(self, text_class: str) -> Colors:
        value = next((t["textClasses"][text_class]["color"] for t in self.themes
                      if t.get("textClasses", {}).get(text_class, {}).get("color")), None)
        return self.colors(value) or self.colors("foreground") or {(37.0, 36.0, 35.0)}

    def colors(self, value: Any) -> Colors:
        """Every color a setting can give; empty if unknown."""
        if isinstance(value, str):
            value = value.strip("'")
            found = rgb(value) if HEX.fullmatch(value) else self.named(value)
            return {found} if found else set()
        if isinstance(value, list):
            return set().union(*(self.colors(v) for v in value))
        if not isinstance(value, dict):
            return set()
        if "ThemeDataColor" in value:
            item = value["ThemeDataColor"]
            color = self.by_id(int(item.get("ColorId", 0)))
            return {tint(color, item.get("Percent", 0) or 0)} if color else set()
        if "Literal" in value:
            return self.colors(value["Literal"].get("Value"))
        if "Measure" in value:
            formula = self.formulas.get(str(value["Measure"].get("Property")).casefold(), "")
            return {rgb(code) for code in HEX.findall(formula)}
        if "Conditional" in value:
            cases = value["Conditional"]
            return self.colors([c.get("Value") for c in cases.get("Cases", [])] + [cases.get("DefaultValue")])
        if "FillRule" in value:
            rule = value["FillRule"].get("FillRule", {})
            stops = [stop.get("color") for kind in rule.values() if isinstance(kind, dict)
                     for stop in kind.values() if isinstance(stop, dict)]
            return self.colors(stops)
        return set().union(*(self.colors(value[k]) for k in ("solid", "color", "expr") if k in value))


# --- Visuals -----------------------------------------------------------------

def state_name(selector: Any) -> str:
    text = str(selector.get("id", "")) if isinstance(selector, dict) else ""
    return next((label for key, label in STATES.items() if key in text), "")


class Look:
    """Settings of one visual, for the whole or for one part of it (a selector), with the theme behind them."""

    def __init__(self, visual: VisualPart, themes: List[Dict[str, Any]]) -> None:
        self.visual, self.themes = visual, themes

    def own(self, name: str, selector: str) -> Dict[str, Any]:
        merged: Dict[str, Any] = {}
        for item in self.visual.objects.get(name, []):
            if json.dumps(item.get("selector"), sort_keys=True) == selector:
                merged.update(item.get("properties", {}))
        return merged

    def value(self, name: str, prop: str, selector: str) -> Any:
        if state_name(json.loads(selector)) and prop not in self.own(name, selector):
            return UNKNOWN  # Power BI picks its own look for a selected or hovered button
        for key in dict.fromkeys((selector, '{"id": "default"}', "null")):
            found = self.own(name, key).get(prop)
            if found is not None:
                return found
        return theme_value(self.themes, self.visual.type, name, prop)

    def selectors(self, part: Part) -> List[str]:
        """The whole visual, and every part of it with a color of its own."""
        found = {"null": None}
        for name, prop in ((part.name, part.color), part.back):
            for item in self.visual.objects.get(name, []):
                selector = item.get("selector")
                if isinstance(selector, dict) and "disabled" in str(selector.get("id", "")):
                    continue
                if isinstance(selector, dict) and "metadata" in selector and selector["metadata"] not in self.visual.fields:
                    continue  # left over from a field that is gone
                if prop in item.get("properties", {}) and selector != {"id": "default"}:
                    found[json.dumps(selector, sort_keys=True)] = None
        return list(found)


def visual_background(visual: VisualPart, parts: ReportParts, palette: Palette) -> Colors:
    own = properties(visual.containers, "background")

    def value(prop: str) -> Any:
        return own.get(prop) if own.get(prop) is not None else theme_value(palette.themes, visual.type, "background", prop)

    see_through = literal_value(value("transparency"))
    see_through = see_through if isinstance(see_through, (int, float)) else 0
    front = palette.colors(value("color")) if value("color") is not None else {palette.by_id(0) or WHITE}
    if literal_value(value("show")) is not False and see_through < SEE_THROUGH:
        return {blend(color, WHITE, see_through) for color in front}
    return behind(visual, parts, palette)


def behind(visual: VisualPart, parts: ReportParts, palette: Palette) -> Colors:
    """What shows through a visual without a background: a shape under it, or the page."""
    x, y, right, bottom = visual.box
    under = [v for v in parts.visuals if v.page == visual.page and v.z < visual.z and not v.hidden and v.type != "group"
             and v.group == visual.group and v.box[0] <= x and v.box[1] <= y and v.box[2] >= right and v.box[3] >= bottom]
    for shape in sorted(under, key=lambda v: -v.z):
        if shape.type == "image":
            return set()
        if shape.type in ("shape", "basicShape"):
            return palette.colors(properties(shape.objects, "fill").get("fillColor"))
    if visual.group:
        return set()
    page = properties(parts.page_objects.get(visual.page, {}), "background")
    if "ResourcePackageItem" in json.dumps(page.get("image")) or theme_value(palette.themes, "page", "background", "image"):
        return set()
    color = page.get("color") if page.get("color") is not None else theme_value(palette.themes, "page", "background", "color")
    see_through = literal_value(page.get("transparency"))
    if see_through is None:
        see_through = literal_value(theme_value(palette.themes, "page", "background", "transparency"))
    found = palette.colors(color) if color is not None else {WHITE}
    return {blend(c, WHITE, see_through if isinstance(see_through, (int, float)) else 0) for c in found}


def textbox_runs(visual: VisualPart) -> Iterator[Tuple[Any, Any, bool]]:
    for item in visual.objects.get("general", []):
        for paragraph in item.get("properties", {}).get("paragraphs", []) or []:
            for run in paragraph.get("textRuns", []):
                style = run.get("textStyle", {})
                if str(run.get("value", "")).strip():
                    yield style.get("color"), style.get("fontSize"), style.get("fontWeight") == "bold"


def needed_for(size: Any, bold: bool) -> float:
    size = float(re.sub(r"[^\d.]", "", size) or 0) if isinstance(size, str) else size or 0
    return LARGE if size >= 18 or (size >= 14 and bold) else NORMAL


def pair(place: str, front: Colors, back: Colors, needed: float) -> Pair:
    if not front or not back:
        return Pair(place, None, needed, "text color unknown" if not front else "background color unknown")
    ratio, a, b = min((contrast(a, b), a, b) for a, b in product(front, back))
    return Pair(place, ratio, needed, f"text {hex_of(a)} on {hex_of(b)}")


def check_visual(visual: VisualPart, parts: ReportParts, palette: Palette) -> Iterator[Pair]:
    place, ground = parts.place(visual), visual_background(visual, parts, palette)
    look = Look(visual, palette.themes)
    if visual.type == "textbox":
        for color, size, bold in textbox_runs(visual):
            yield pair(f"{place}: text", palette.colors(color) if color else palette.text("label"), ground, needed_for(size, bold))
        return
    title = properties(visual.containers, "title")

    def titled(prop: str) -> Any:
        return title.get(prop) if title.get(prop) is not None else theme_value(palette.themes, visual.type, "title", prop)

    if (has_chart_title(visual.type) or "text" in title) and literal_value(titled("show")) is not False:
        back = palette.colors(titled("background")) if titled("background") is not None else ground
        front = palette.colors(titled("fontColor")) if titled("fontColor") is not None else palette.text("title")
        yield pair(f"{place}: title", front, back,
                   needed_for(literal_value(titled("fontSize")), literal_value(titled("bold")) is True))
    seen = set()
    for part in PARTS.get(visual.type, []):
        if part.name.startswith("referenceLabel") and "referenceLabel" not in visual.objects:
            continue
        for selector in look.selectors(part):
            show = literal_value(look.value(part.name, "show", selector))
            if show is False or (show is None and part.name in HIDDEN_BY_DEFAULT and part.name != "referenceLabelDetail"):
                continue
            color = look.value(part.name, part.color, selector)
            if color is None and part.label == "colored cells":
                if look.value(*part.back, selector) is None:
                    continue
                color = look.value(part.name, "fontColorPrimary", selector)
            back_value = look.value(*part.back, selector) if part.back[0] else None
            back = palette.colors(back_value) if back_value is not None else ground
            if part.back[0] and part.back[0] != part.name:
                see_through = literal_value(look.value(part.back[0], "transparency", selector))
                if literal_value(look.value(part.back[0], "show", selector)) is False or (see_through or 0) >= SEE_THROUGH:
                    back = ground
            label = f"{place}: {part.label}"
            if part.name == "labels" and visual.type != "card":
                inside = str(literal_value(look.value("labels", "labelPosition", selector)) or "")
                if literal_value(look.value("labels", "enableBackground", selector)) is not True:
                    back = ground
                    if inside.startswith("Inside") or visual.type.startswith(("stacked", "hundred")) or visual.type in ("barChart", "columnChart", "treemap"):
                        back = set()  # on top of the bars
            state = state_name(json.loads(selector))
            result = pair(label + (f" ({state})" if state else ""),
                          palette.colors(color) if color is not None else palette.text(part.text_class), back,
                          needed_for(literal_value(look.value(part.name, part.size, selector)),
                                     literal_value(look.value(part.name, part.bold, selector)) is True))
            if result not in seen:
                seen.add(result)
                yield result


def check_report(parts: ReportParts, palette: Palette, page: Optional[str] = None) -> List[Pair]:
    return [found for visual in parts.visuals
            if not visual.hidden and (not page or parts.pages[visual.page].casefold() == page.casefold())
            for found in check_visual(visual, parts, palette)]


def load_palette(path: Path) -> Palette:
    if path.is_dir():
        model = model_folder(path)
        formulas = {f.owner.partition(" ")[2].casefold(): body for _, f, body in iter_dax(read_folder(model))
                    if f.owner.startswith("measure ")} if model else {}
        return Palette(report_themes(path), formulas)
    collection = parsed(read_layout(path).get("config"), {}).get("themeCollection", {})
    with zipfile.ZipFile(path) as archive:
        themes = load_themes(collection, archive.namelist(), archive.read)
    return Palette(themes, {m["name"].casefold(): m["expression"] for m in load_model(path)["measures"]})


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--page", help="Only this page.")
    parser.add_argument("--all", action="store_true", help="List every item, also what could not be checked.")
    args = parser.parse_args()
    try:
        parts = load_parts(args.report)
        if args.page and args.page.casefold() not in {name.casefold() for name in parts.pages.values()}:
            raise ValueError(f'there is no page "{args.page}"')
        pairs = check_report(parts, load_palette(args.report), args.page)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Could not read {args.report}: {error}", file=sys.stderr)
        return 2
    weak = sorted((p for p in pairs if p.ratio is not None and p.ratio < p.needed), key=lambda p: p.ratio or 0)
    unknown = [p for p in pairs if p.ratio is None]
    for item in weak if args.all else weak[:2 * SHOWN]:
        print(f"  WARN {item.ratio:4.1f} (needs {item.needed:g})  {item.place}, {item.detail}")
    if len(weak) > 2 * SHOWN and not args.all:
        print(f"       ... and {len(weak) - 2 * SHOWN} more (add --all to see everything)")
    if args.all:
        for item in unknown:
            print(f"  not checked  {item.place}, {item.detail}")
    print(f"{len(pairs) - len(unknown)} color pairs checked, {len(weak)} hard to read, {len(unknown)} could not be checked.")
    return 1 if weak else 0


if __name__ == "__main__":
    sys.exit(main())
