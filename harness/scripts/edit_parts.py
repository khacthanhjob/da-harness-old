"""Edits of report files that other tools do not have; used through report_tool.py as `edit <command>`.

  copy-page <page> <new name>                    a whole page; links between its visuals lead to the copies
  rename-page <page> <new name>                  only the name readers see
  copy-visual <visual> <from page> <to page> [<x> <y>]
  swap-field <page | all> <old> <new> [<visual>] show another measure or column; keeps role, format, sorting
  copy-format <page> <visual> <to page> <visual ...>   colors, fonts and other settings, to visuals of the same type
  align <page> <left|right|top|bottom|center|middle|width|height> <visual> <visual ...>   like the first one
  distribute <page> <across|down> <visual> <visual> <visual ...>   the same space between them
  order <page> <front|back> <visual>             which visual lies on top
  add-image <page> <picture> <x> <y> <width> <height>
<old> and <new>: [Measure] or Table[Column], both of the same kind. <old> may be gone from the model: this repairs
visuals that still show it.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Tuple

from build_card import find_page
from rename_field import same
from tmdl import Names, model_folder, names_in, read_folder

Item = Dict[str, Any]


class Field(NamedTuple):
    kind: str  # "Measure" or "Column"
    table: str
    name: str

    @property
    def ref(self) -> str:
        return f"{self.table}.{self.name}"


def read(path: Path) -> Item:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path: Path, data: Item) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def new_id() -> str:
    return uuid.uuid4().hex[:20]


def with_new_ids(node: Any, ids: Dict[str, str]) -> Any:
    """Ids are replaced as whole texts and keys, also inside a literal: 'id'."""
    if isinstance(node, dict):
        return {ids.get(key, key): with_new_ids(value, ids) for key, value in node.items()}
    if isinstance(node, list):
        return [with_new_ids(value, ids) for value in node]
    if isinstance(node, str):
        if node[:1] == "'" and node[1:-1] in ids:
            return f"'{ids[node[1:-1]]}'"
        return ids.get(node, node)
    return node


def filter_ids(item: Item) -> Dict[str, str]:
    """A filter needs a name that no other filter of the report has."""
    return {f["name"]: new_id() for f in item.get("filterConfig", {}).get("filters", []) if f.get("name")}


def check_new_name(report: Path, name: str) -> None:
    pages = [read(p)["displayName"].casefold() for p in (report / "definition/pages").glob("*/page.json")]
    if not name.strip():
        raise ValueError("the page name may not be empty")
    if name.casefold() in pages:
        raise ValueError(f"there already is a page {name}")


def copy_page(report: Path, page: str, name: str) -> None:
    source = find_page(report, page)
    check_new_name(report, name)
    data = read(source)
    visuals = [read(path) for path in sorted(source.parent.glob("visuals/*/visual.json"))]
    ids = {item["name"]: new_id() for item in visuals}
    ids[data["name"]] = new_id()
    for item in (data, *visuals):
        ids.update(filter_ids(item))
    folder = source.parent.parent / ids[data["name"]]
    shown = data["displayName"]
    data = with_new_ids(data, ids)
    data["displayName"] = name
    write(folder / "page.json", data)
    for file in sorted(source.parent.glob("visuals/*/*.json")):  # also mobile.json
        old = read(file.parent / "visual.json")["name"]
        write(folder / "visuals" / ids[old] / file.name, with_new_ids(read(file), ids))
    index = source.parent.parent / "pages.json"
    order = read(index)
    position = order["pageOrder"].index(source.parent.name) if source.parent.name in order.get("pageOrder", []) else len(order.get("pageOrder", [])) - 1
    order.setdefault("pageOrder", []).insert(position + 1, data["name"])
    write(index, order)
    print(f"Copied {len(visuals)} visuals of {shown}. The page title is inside a visual and still shows the old name: edit it or run header_rows.py.")


def rename_page(report: Path, page: str, name: str) -> None:
    path = find_page(report, page)
    data = read(path)
    if not same(name, data["displayName"]):
        check_new_name(report, name)
    write(path, {**data, "displayName": name})


def find_visual(page: Path, key: str) -> Tuple[Path, Item]:
    """By id, or the start of it."""
    found = [(path, item) for path in sorted(page.parent.glob("visuals/*/visual.json"))
             for item in [read(path)] if item["name"].startswith(key)]
    exact = [f for f in found if f[1]["name"] == key]
    if len(exact or found) != 1:
        raise ValueError(f"{'several visuals' if found else 'no visual'} {key} on this page")
    return (exact or found)[0]


def copy_visual(report: Path, visual: str, page: str, target: str, x: str = "", y: str = "") -> None:
    source, goal = find_page(report, page), find_page(report, target)
    path, item = find_visual(source, visual)
    if "visualGroup" in item:
        raise ValueError("a whole group cannot be copied; copy its visuals one by one")
    ids = {item["name"]: new_id(), **filter_ids(item)}
    copy = with_new_ids(item, ids)
    group = copy.pop("parentGroupName", None)
    if group and not (x and y):
        raise ValueError("the visual is in a group, so give its place x y on the new page")
    if x and y:
        copy["position"].update(x=float(x), y=float(y))
    copy["position"].pop("tabOrder", None)
    # The same slicer on two pages keeps its own choice, unless the user links them in Power BI.
    copy.get("visual", {}).pop("syncGroup", None)
    for file in path.parent.glob("*.json"):
        write(goal.parent / "visuals" / copy["name"] / file.name, copy if file.name == path.name else with_new_ids(read(file), ids))
    print(f"New visual: {copy['name']}. Once written, run tab_order.py.")


def find_field(text: str, names: Names) -> Field:
    table, _, name = text.strip().partition("[")
    table, name = table.strip().strip("'"), name.rstrip("]")
    if not name:
        raise ValueError(f"write {text} as [Measure] or Table[Column]")
    found = [Field("Measure", t.name, t.measures[name.casefold()]) for t in names.values()
             if name.casefold() in t.measures and (not table or same(table, t.name))]
    if table:
        found += [Field("Column", t.name, t.columns[name.casefold()]) for t in names.values()
                  if name.casefold() in t.columns and same(table, t.name)]
    if len(found) != 1:
        raise ValueError(f"the model has {'several' if found else 'no'} {text}")
    return found[0]


def swap_in(node: Any, old: Field, new: Field) -> int:
    """Change the references in place. Returns how many."""
    if isinstance(node, list):
        return sum(swap_in(item, old, new) for item in node)
    if not isinstance(node, dict):
        return 0
    count = 0
    if isinstance(node.get("field"), dict) and node.get("nativeQueryRef") == old.name:
        node["nativeQueryRef"] = new.name
    for key in ("queryRef", "metadata"):
        value = node.get(key)
        if value == old.ref:
            node[key] = new.ref
        elif isinstance(value, str) and value.endswith(f"({old.ref})"):
            node[key] = f"{value[:-len(old.ref) - 1]}{new.ref})"
    inner = node.get(old.kind)
    if isinstance(inner, dict) and same(inner.get("Property"), old.name):
        source = inner.get("Expression", {}).get("SourceRef", {})
        if same(source.get("Entity"), old.table) and source.get("Schema") != "extension":
            inner["Property"], source["Entity"] = new.name, new.table
            count += 1
    return count + sum(swap_in(value, old, new) for value in node.values())


def swap_field(report: Path, page: str, old: str, new: str, visual: str = "") -> None:
    folder = model_folder(report)
    if not folder:
        raise ValueError("the .SemanticModel next to the report is needed to tell columns from measures")
    names = names_in(read_folder(folder))
    after = find_field(new, names)
    try:
        before = find_field(old, names)
    except ValueError:
        table, _, name = old.strip().partition("[")
        if not table or not name:
            raise ValueError(f"the model has no {old}; if it was deleted, write the table name too: Table[Name]") from None
        before = Field(after.kind, table.strip().strip("'"), name.rstrip("]"))
    if before.kind != after.kind:
        raise ValueError("both fields must be of the same kind: two measures or two columns")
    pages = sorted((report / "definition/pages").glob("*/page.json")) if page == "all" else [find_page(report, page)]
    paths = [p for one in pages for p in ([find_visual(one, visual)[0]] if visual else sorted(one.parent.glob("visuals/*/visual.json")))]
    changed = 0
    for path in paths:
        item = read(path)
        filters = item.get("filterConfig", {}).get("filters", [])
        active = [f for f in filters if f.get("filter")]
        kept = json.dumps(active)
        if active:
            item["filterConfig"]["filters"] = [f for f in filters if not f.get("filter")]
        query = item.get("visual", {}).get("query", {}).get("queryState", {})
        shown = [p.get("queryRef") for role in query.values() for p in role.get("projections", [])]
        if before.ref in shown and after.ref in shown:
            print(f"WARN {item['name']} already has {new}, left as it is")
            continue
        count = swap_in(item, before, after)
        if active:
            item["filterConfig"]["filters"] = filters
        if not count:
            continue
        changed += 1
        write(path, item)
        renamed = [p["displayName"] for role in query.values() for p in role.get("projections", [])
                   if p.get("queryRef") == after.ref and p.get("displayName")]
        if renamed:
            print(f"WARN {item['name']}: the display name still is {', '.join(renamed)}")
        if json.dumps(before.name)[1:-1] in kept:
            print(f"WARN {item['name']}: the filter still uses {old}")
    if not changed:
        raise ValueError(f"no visual uses {old}")
    print(f"Changed in {changed} visuals. Check their titles.")


def copy_format(report: Path, page: str, visual: str, target: str, *visuals: str) -> None:
    """What belongs to the content stays: title, subtitle, alt text, links, and settings of single fields."""
    _, source = find_visual(find_page(report, page), visual)
    look = source.get("visual", {})
    if not look:
        raise ValueError("a group has no formatting to copy")

    def general(entries: List[Item]) -> List[Item]:
        return [e for e in entries if "metadata" not in e.get("selector", {}) and "data" not in e.get("selector", {})]

    for key in visuals:
        path, item = find_visual(find_page(report, target), key)
        goal = item.get("visual", {})
        if goal.get("visualType") != look.get("visualType"):
            raise ValueError(f"{key} is a {goal.get('visualType')}, not the same type as {look.get('visualType')}")
        objects = {name: general(entries) for name, entries in look.get("objects", {}).items() if name != "general"}
        for name, entries in goal.get("objects", {}).items():
            own = entries if name == "general" else [e for e in entries if e not in general(entries)]
            objects[name] = objects.get(name, []) + own
        goal["objects"] = json.loads(json.dumps({name: entries for name, entries in objects.items() if entries}))
        frame, old = json.loads(json.dumps(look.get("visualContainerObjects", {}))), goal.get("visualContainerObjects", {})
        for name in CONTENT:
            frame.pop(name, None)
            if name in old:
                frame[name] = old[name]
        for name in ("title", "subTitle"):
            for entry in frame.get(name, []):
                entry.get("properties", {}).pop("text", None)
            text = next((e["properties"]["text"] for e in old.get(name, []) if "text" in e.get("properties", {})), None)
            if text:
                frame.setdefault(name, [{"properties": {}}])[0].setdefault("properties", {})["text"] = text
        goal["visualContainerObjects"] = frame
        write(path, item)


def placed(report: Path, page: str, keys: Tuple[str, ...]) -> List[Tuple[Path, Item]]:
    found = [find_visual(find_page(report, page), key) for key in keys]
    if len({item["name"] for _, item in found}) < len(found):
        raise ValueError("a visual is named twice")
    if len({item.get("parentGroupName") for _, item in found}) > 1:
        raise ValueError("the visuals must all be in one group, or all outside groups")
    return found


def align(report: Path, page: str, side: str, *keys: str) -> None:
    if side not in SIDES:
        raise ValueError(f"choose one of: {', '.join(SIDES)}")
    (_, first), *others = placed(report, page, keys)
    start, size, share = SIDES[side]
    for path, item in others:
        here, goal = item["position"], first["position"]
        if share is None:
            here[size] = goal[size]
        else:
            here[start] = goal[start] + (goal[size] - here[size]) * share
        write(path, item)


def distribute(report: Path, page: str, way: str, *keys: str) -> None:
    if way not in ("across", "down"):
        raise ValueError("choose across or down")
    start, size = ("x", "width") if way == "across" else ("y", "height")
    found = sorted(placed(report, page, keys), key=lambda f: f[1]["position"][start])
    boxes = [item["position"] for _, item in found]
    gap = (boxes[-1][start] - boxes[0][start] - sum(b[size] for b in boxes[:-1])) / (len(boxes) - 1)
    if gap < 0:
        raise ValueError("not enough room: the visuals would overlap")
    for (path, item), before in zip(found[1:-1], boxes):
        item["position"][start] = round(before[start] + before[size] + gap, 2)
        write(path, item)


def order(report: Path, page: str, side: str, visual: str) -> None:
    if side not in ("front", "back"):
        raise ValueError("choose front or back")
    source = find_page(report, page)
    path, item = find_visual(source, visual)
    levels = [read(p)["position"].get("z", 0) for p in source.parent.glob("visuals/*/visual.json") if p != path]
    if side == "back" and levels and min(levels) <= 0:  # keep them all above zero
        for other in source.parent.glob("visuals/*/visual.json"):
            data = read(other)
            data["position"]["z"] = data["position"].get("z", 0) + 1 - min(levels)
            write(other, data)
        levels = [1]
    item["position"]["z"] = max(levels, default=0) + 1 if side == "front" else max(0, min(levels, default=1) - 1)
    write(path, item)


def add_image(report: Path, page: str, file: str, *box: str) -> None:
    picture = Path(file)
    if picture.suffix.lower() not in PICTURES or not picture.is_file():
        raise ValueError(f"a picture file is needed: {', '.join(PICTURES)}: {file}")
    x, y, width, height = map(float, box)
    source, content = find_page(report, page), picture.read_bytes()
    folder = report / "StaticResources" / "RegisteredResources"
    name = f"{picture.stem}{hashlib.sha256(content).hexdigest()[:16]}{picture.suffix.lower()}"  # the same picture only once
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(content)
    index = report / "definition/report.json"
    settings = read(index)
    packages = settings.setdefault("resourcePackages", [])
    package = next((p for p in packages if p.get("name") == "RegisteredResources"), None)
    if package is None:
        package = {"name": "RegisteredResources", "type": "RegisteredResources", "items": []}
        packages.append(package)
    if not any(i.get("name") == name for i in package["items"]):
        package["items"].append({"name": name, "path": name, "type": "Image"})
        write(index, settings)
    others = [read(p) for p in source.parent.glob("visuals/*/visual.json")]
    item: Item = {"name": new_id(), "position": {
        "x": x, "y": y, "z": max((o["position"].get("z", 0) for o in others), default=0) + 1, "width": width, "height": height},
        "visual": {"visualType": "image", "objects": {"general": [{"properties": {"imageUrl": {"expr": {"ResourcePackageItem": {
            "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": name}}}}}]}, "drillFilterOtherVisuals": True}}
    schema = next((o["$schema"] for o in others if "$schema" in o), None)
    write(source.parent / "visuals" / item["name"] / "visual.json", {**({"$schema": schema} if schema else {}), **item})
    print(f"New visual: {item['name']}. Once written, run tab_order.py.")


PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".svg")
CONTENT = ("general", "visualLink", "visualTooltip")
SIDES = {"left": ("x", "width", 0), "center": ("x", "width", .5), "right": ("x", "width", 1), "width": ("x", "width", None),
         "top": ("y", "height", 0), "middle": ("y", "height", .5), "bottom": ("y", "height", 1), "height": ("y", "height", None)}
MANY = 99
COMMANDS: Dict[str, Tuple[Callable[..., None], int, int]] = {
    "copy-page": (copy_page, 2, 2), "rename-page": (rename_page, 2, 2),
    "copy-visual": (copy_visual, 3, 5), "swap-field": (swap_field, 3, 4),
    "copy-format": (copy_format, 4, MANY), "align": (align, 4, MANY), "distribute": (distribute, 5, MANY),
    "order": (order, 3, 3), "add-image": (add_image, 6, 6),
}


def edit(report: Path, words: List[str]) -> None:
    command = COMMANDS.get(words[0]) if words else None
    if not command or not command[1] <= len(words) - 1 <= command[2] or len(words) == 5 and words[0] == "copy-visual":
        raise ValueError(f"usage:\n{__doc__}")
    command[0](report, *words[1:])
