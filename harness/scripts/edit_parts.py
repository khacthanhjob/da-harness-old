"""Edits of report files that other tools do not have; used through report_tool.py as `edit <command>`.

  copy-page <page> <new name>                    a whole page; links between its visuals lead to the copies
  rename-page <page> <new name>                  only the name readers see
  copy-visual <visual> <from page> <to page> [<x> <y>]
  swap-field <page | all> <old> <new> [<visual>] show another measure or column; keeps role, format, sorting
<old> and <new>: [Measure] or Table[Column], both of the same kind.
"""
from __future__ import annotations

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
        raise ValueError("tên trang không được để trống")
    if name.casefold() in pages:
        raise ValueError(f"đã có trang {name}")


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
    print(f"Đã chép {len(visuals)} visual của {shown}. Tiêu đề trang nằm trong visual nên vẫn là tên cũ: sửa tay hoặc chạy header_rows.py.")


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
        raise ValueError(f"{'nhiều' if found else 'không có'} visual {key} trên trang này")
    return (exact or found)[0]


def copy_visual(report: Path, visual: str, page: str, target: str, x: str = "", y: str = "") -> None:
    source, goal = find_page(report, page), find_page(report, target)
    path, item = find_visual(source, visual)
    if "visualGroup" in item:
        raise ValueError("chưa chép được cả nhóm; hãy chép từng visual trong nhóm")
    ids = {item["name"]: new_id(), **filter_ids(item)}
    copy = with_new_ids(item, ids)
    group = copy.pop("parentGroupName", None)
    if group and not (x and y):
        raise ValueError("visual nằm trong nhóm nên cần cho biết vị trí x y trên trang mới")
    if x and y:
        copy["position"].update(x=float(x), y=float(y))
    copy["position"].pop("tabOrder", None)
    # The same slicer on two pages keeps its own choice, unless the user links them in Power BI.
    copy.get("visual", {}).pop("syncGroup", None)
    for file in path.parent.glob("*.json"):
        write(goal.parent / "visuals" / copy["name"] / file.name, copy if file.name == path.name else with_new_ids(read(file), ids))
    print(f"Visual mới: {copy['name']}. Sau khi ghi, chạy tab_order.py.")


def find_field(text: str, names: Names) -> Field:
    table, _, name = text.strip().partition("[")
    table, name = table.strip().strip("'"), name.rstrip("]")
    if not name:
        raise ValueError(f"viết {text} là [Measure] hoặc Bảng[Cột]")
    found = [Field("Measure", t.name, t.measures[name.casefold()]) for t in names.values()
             if name.casefold() in t.measures and (not table or same(table, t.name))]
    if table:
        found += [Field("Column", t.name, t.columns[name.casefold()]) for t in names.values()
                  if name.casefold() in t.columns and same(table, t.name)]
    if len(found) != 1:
        raise ValueError(f"model {'có nhiều' if found else 'không có'} {text}")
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
        raise ValueError("cần model .SemanticModel cạnh báo cáo để biết trường nào là cột, trường nào là measure")
    names = names_in(read_folder(folder))
    before, after = find_field(old, names), find_field(new, names)
    if before.kind != after.kind:
        raise ValueError("hai trường phải cùng loại: cùng là measure hoặc cùng là cột")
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
            print(f"NHẮC {item['name']} đã có sẵn {new} nên giữ nguyên")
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
            print(f"NHẮC {item['name']}: tên hiển thị vẫn là {', '.join(renamed)}")
        if json.dumps(before.name)[1:-1] in kept:
            print(f"NHẮC {item['name']}: bộ lọc vẫn dùng {old}")
    if not changed:
        raise ValueError(f"không visual nào dùng {old}")
    print(f"Đã đổi ở {changed} visual. Kiểm tra lại tiêu đề của chúng.")


COMMANDS: Dict[str, Tuple[Callable[..., None], int, int]] = {
    "copy-page": (copy_page, 2, 2), "rename-page": (rename_page, 2, 2),
    "copy-visual": (copy_visual, 3, 5), "swap-field": (swap_field, 3, 4),
}


def edit(report: Path, words: List[str]) -> None:
    command = COMMANDS.get(words[0]) if words else None
    if not command or not command[1] <= len(words) - 1 <= command[2] or len(words) == 5 and words[0] == "copy-visual":
        raise ValueError(f"cách dùng:\n{__doc__}")
    command[0](report, *words[1:])
