"""The pages, visuals, bookmarks and field references of a report, the same for a .pbix and a PBIR .Report folder."""
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

from report_refs import read_layout


class Ref(NamedTuple):
    """A field of the model that a report refers to."""
    kind: str  # "Column", "Measure" or "Hierarchy"
    table: str
    name: str
    in_report: bool = False  # the measure is defined in the report itself

    def __str__(self) -> str:
        return f"{self.table}[{self.name}]"


@dataclass
class VisualPart:
    id: str
    page: str  # page id
    type: str  # "group" for a group
    group: str = ""  # id of the group it is in
    hidden: bool = False
    fields: Dict[str, Any] = field(default_factory=dict)  # queryRef -> expression of what it shows
    sort: Any = None
    objects: Dict[str, Any] = field(default_factory=dict)
    containers: Dict[str, Any] = field(default_factory=dict)  # title, background, action...
    filters: List[Dict[str, Any]] = field(default_factory=list)
    box: Tuple[float, float, float, float] = (0, 0, 0, 0)  # left, top, right, bottom
    z: float = 0
    keeps_empty: bool = False  # "Show items with no data"


def box_of(p: Dict[str, Any]) -> Tuple[float, float, float, float]:
    x, y = p.get("x", 0), p.get("y", 0)
    return x, y, x + p.get("width", 0), y + p.get("height", 0)


@dataclass
class Bookmark:
    id: str
    name: str
    state: Dict[str, Any]
    options: Dict[str, Any]
    group: str = ""  # id of the bookmark group


@dataclass
class ReportParts:
    pages: Dict[str, str] = field(default_factory=dict)  # id -> display name
    visuals: List[VisualPart] = field(default_factory=list)
    page_filters: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)  # "" = the whole report
    page_objects: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    interactions: Dict[str, List[Tuple[str, str]]] = field(default_factory=dict)
    bookmarks: List[Bookmark] = field(default_factory=list)
    own_measures: Set[Tuple[str, str]] = field(default_factory=set)  # (table, name), lower case
    custom_visuals: Set[str] = field(default_factory=set)
    images: Set[str] = field(default_factory=set)
    hidden_pages: Set[str] = field(default_factory=set)
    page_types: Dict[str, str] = field(default_factory=dict)  # "Tooltip", "Drillthrough"; only from a .Report folder
    first_page: str = ""  # the page the report opens on; only from a .Report folder
    missing_order: List[str] = field(default_factory=list)  # ids in the page order without a page

    def place(self, visual: VisualPart) -> str:
        return f"{self.pages.get(visual.page, visual.page)} / {visual.type} ({visual.id[:8]})"


def source_table(node: Any, aliases: Dict[str, str]) -> Tuple[Optional[str], bool]:
    """Table of an `Expression`, and whether the field is defined in the report."""
    source = node.get("SourceRef") if isinstance(node, dict) else None
    if not isinstance(source, dict):
        return None, False
    return source.get("Entity") or aliases.get(source.get("Source", "")), source.get("Schema") == "extension"


def aliases_of(node: Dict[str, Any], outer: Dict[str, str]) -> Dict[str, str]:
    """Short table names that a query declares in `From`."""
    own = {f["Name"]: f["Entity"] for f in node.get("From", []) if isinstance(f, dict) and "Entity" in f} \
        if isinstance(node.get("From"), list) else {}
    return {**outer, **own} if own else outer


def field_refs(node: Any, aliases: Optional[Dict[str, str]] = None) -> Iterator[Ref]:
    aliases = aliases or {}
    if isinstance(node, list):
        for item in node:
            yield from field_refs(item, aliases)
    elif isinstance(node, dict):
        aliases = aliases_of(node, aliases)
        for kind in ("Column", "Measure", "Hierarchy"):
            item = node.get(kind)
            if not isinstance(item, dict):
                continue
            name = item.get("Hierarchy" if kind == "Hierarchy" else "Property")
            table, in_report = source_table(item.get("Expression"), aliases)
            if table and isinstance(name, str):
                yield Ref(kind, table, name, in_report)
        variation = node.get("PropertyVariationSource")
        if isinstance(variation, dict):
            table, _ = source_table(variation.get("Expression"), aliases)
            if table and isinstance(variation.get("Property"), str):
                yield Ref("Column", table, variation["Property"])
        for value in node.values():
            yield from field_refs(value, aliases)


def literal_text(value: Any) -> Optional[str]:
    """The text of a literal such as {"expr": {"Literal": {"Value": "'abc'"}}}; None for anything else."""
    text = value.get("expr", {}).get("Literal", {}).get("Value") if isinstance(value, dict) else None
    return text[1:-1].replace("''", "'") if isinstance(text, str) and text[:1] == "'" else None


def properties(objects: Dict[str, Any], name: str) -> Dict[str, Any]:
    merged: Dict[str, Any] = {}
    for item in objects.get(name, []):
        merged.update(item.get("properties", {}))
    return merged


def parsed(text: Any, default: Any) -> Any:
    return json.loads(text) if isinstance(text, str) and text else text or default


def add_extension(parts: ReportParts, extension: Dict[str, Any]) -> None:
    for entity in extension.get("entities", []):
        for measure in entity.get("measures", []):
            parts.own_measures.add((entity["name"].lower(), measure["name"].lower()))


def add_bookmarks(parts: ReportParts, items: List[Dict[str, Any]], group: str = "") -> None:
    for item in items:
        if "children" in item:
            add_bookmarks(parts, item["children"], item["name"])
        elif "explorationState" in item:
            parts.bookmarks.append(Bookmark(
                item["name"], item.get("displayName", item["name"]), item["explorationState"],
                item.get("options", {}), group))


def from_pbix(path: Path) -> ReportParts:
    layout = read_layout(path)
    config = parsed(layout.get("config"), {})
    parts = ReportParts()
    parts.page_filters[""] = parsed(layout.get("filters"), [])
    parts.custom_visuals = set(layout.get("publicCustomVisuals") or [])
    for package in parsed(layout.get("resourcePackages"), []):
        package = package.get("resourcePackage", package)
        if package.get("name") == "RegisteredResources":
            parts.images |= {i["name"] for i in package.get("items", []) if i.get("type") == 100}
        elif package.get("type") not in (1, 2):
            parts.custom_visuals.add(package["name"])
    for extension in config.get("modelExtensions", []):
        add_extension(parts, extension)
    add_bookmarks(parts, config.get("bookmarks", []))
    for section in layout["sections"]:
        page, page_config = section["name"], parsed(section.get("config"), {})
        parts.pages[page] = section["displayName"]
        parts.page_filters[page] = parsed(section.get("filters"), [])
        parts.page_objects[page] = page_config.get("objects", {})
        if page_config.get("visibility") == 1:
            parts.hidden_pages.add(page)
        parts.interactions[page] = [(r["source"], r["target"]) for r in page_config.get("relationships", [])]
        for container in section["visualContainers"]:
            item = json.loads(container["config"])
            visual = item.get("singleVisual", {})
            query = visual.get("prototypeQuery", {})
            aliases = aliases_of(query, {})
            selected = {s.get("Name"): with_tables(s, aliases) for s in query.get("Select", [])}
            shown = [p["queryRef"] for role in visual.get("projections", {}).values() for p in role]
            parts.visuals.append(VisualPart(
                item["name"], page, visual.get("visualType", "group"), item.get("parentGroupName", ""),
                visual.get("display", {}).get("mode") == "hidden",
                {ref: selected.get(ref) for ref in shown}, with_tables(query.get("OrderBy", []), aliases),
                visual.get("objects", {}), visual.get("vcObjects", {}), parsed(container.get("filters"), []),
                box_of(container), container.get("z", 0)))
    return parts


def with_tables(node: Any, aliases: Dict[str, str]) -> Any:
    """A copy with the table names in place of the short ones."""
    if isinstance(node, list):
        return [with_tables(item, aliases) for item in node]
    if not isinstance(node, dict):
        return node
    copy = {key: with_tables(value, aliases) for key, value in node.items()}
    if copy.get("Source") in aliases and "Entity" not in copy:
        copy["Entity"] = aliases[copy.pop("Source")]
    return copy


def from_pbir(folder: Path) -> ReportParts:
    def read(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}

    definition = folder / "definition"
    if not (definition / "pages").is_dir():
        raise ValueError("definition/pages not found; the .Report folder must be in PBIR format")
    parts, report = ReportParts(), read(definition / "report.json")
    parts.page_filters[""] = report.get("filterConfig", {}).get("filters", [])
    parts.custom_visuals = set(report.get("publicCustomVisuals") or [])
    for package in report.get("resourcePackages", []):
        if package.get("name") == "RegisteredResources":
            parts.images |= {i["name"] for i in package.get("items", []) if i.get("type") == "Image"}
        elif package.get("type") == "CustomVisual":
            parts.custom_visuals.add(package["name"])
    add_extension(parts, read(definition / "reportExtensions.json"))

    groups = {child: item["name"] for item in read(definition / "bookmarks" / "bookmarks.json").get("items", [])
              for child in item.get("children", [])}
    for path in sorted((definition / "bookmarks").glob("*.bookmark.json")):
        item = read(path)
        add_bookmarks(parts, [item], groups.get(item["name"], ""))

    for page_file in sorted((definition / "pages").glob("*/page.json")):
        page = read(page_file)
        key = page["name"]
        parts.pages[key] = page["displayName"]
        parts.page_filters[key] = page.get("filterConfig", {}).get("filters", [])
        parts.page_objects[key] = page.get("objects", {})
        if page.get("visibility") == "HiddenInViewMode":
            parts.hidden_pages.add(key)
        parts.page_types[key] = page.get("pageBinding", {}).get("type") or page.get("type", "")
        parts.interactions[key] = [(i["source"], i["target"]) for i in page.get("visualInteractions", [])]
        for visual_file in sorted(page_file.parent.glob("visuals/*/visual.json")):
            item = read(visual_file)
            visual = item.get("visual", {})
            query = visual.get("query", {})
            projections = [p for state in query.get("queryState", {}).values() for p in state.get("projections", [])]
            parts.visuals.append(VisualPart(
                item["name"], key, visual.get("visualType", "group"), item.get("parentGroupName", ""),
                bool(item.get("isHidden")), {p.get("queryRef", ""): p.get("field") for p in projections},
                query.get("sortDefinition"), visual.get("objects", {}), visual.get("visualContainerObjects", {}),
                item.get("filterConfig", {}).get("filters", []), box_of(item.get("position", {})),
                item.get("position", {}).get("z", 0),
                any(state.get("showAll") for state in query.get("queryState", {}).values())))
    order = read(definition / "pages" / "pages.json")
    parts.first_page = order.get("activePageName", "")
    parts.missing_order = sorted({*order.get("pageOrder", []), *filter(None, [order.get("activePageName")])} - set(parts.pages))
    return parts


def load_parts(path: Path) -> ReportParts:
    try:
        return from_pbir(path) if path.is_dir() else from_pbix(path)
    except zipfile.BadZipFile as error:
        raise ValueError(f"broken .pbix file: {error}") from error
