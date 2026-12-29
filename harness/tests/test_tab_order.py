import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from tab_order import order_items, order_page  # noqa: E402


def item(name, x, y, width=100, height=50, order=None, z=1, group=None):
    position = {"x": x, "y": y, "z": z, "width": width, "height": height}
    if order is not None:
        position["tabOrder"] = order
    return {"name": name, "position": position, **({"parentGroupName": group} if group else {})}


def names(items):
    return [i["name"] for i in sorted(items, key=lambda i: i["position"]["tabOrder"])]


class TabOrderTest(unittest.TestCase):
    def test_reads_rows_from_left_to_right(self):
        items = [item("c", 0, 100), item("b", 200, 4), item("a", 0, 10)]
        self.assertTrue(order_items(items))
        self.assertEqual(names(items), ["a", "b", "c"])

    def test_an_order_that_already_fits_is_kept(self):
        items = [item("a", 0, 0, order=1000), item("b", 200, 0, order=5000)]
        self.assertEqual(order_items(items), [])
        self.assertEqual([i["position"]["tabOrder"] for i in items], [1000, 5000])

    def test_finds_duplicates_and_wrong_order(self):
        self.assertTrue(order_items([item("a", 0, 0, order=1), item("b", 200, 0, order=1)]))
        self.assertTrue(order_items([item("a", 0, 0, order=2), item("b", 200, 0, order=1)]))

    def test_a_visual_taken_out_stays_out(self):
        items = [item("a", 0, 0), item("out", 200, 0, order=-1)]
        order_items(items)
        self.assertEqual(items[1]["position"]["tabOrder"], -1)

    def test_background_shape_comes_last(self):
        items = [item("shape", 0, 0, 500, 500, z=0), item("a", 10, 10), item("b", 10, 100)]
        order_items(items)
        self.assertEqual(names(items), ["a", "b", "shape"])

    def test_groups_are_numbered_apart(self):
        items = [item("group", 0, 0), item("x", 50, 0, group="group"), item("y", 0, 0, group="group")]
        order_items(items)
        self.assertEqual([i["position"]["tabOrder"] for i in items], [0, 1, 0])

    def test_writes_only_what_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder)
            for data in (item("a", 0, 0, order=0), item("b", 200, 0)):
                path = page / "visuals" / data["name"] / "visual.json"
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(data), encoding="utf-8")
            before = (page / "visuals/a/visual.json").read_bytes()
            self.assertTrue(order_page(page))
            self.assertFalse(order_page(page))
            self.assertEqual((page / "visuals/b/visual.json").exists(), True)
            self.assertEqual(json.loads((page / "visuals/b/visual.json").read_text(encoding="utf-8"))["position"]["tabOrder"], 1)
            self.assertEqual((page / "visuals/a/visual.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
