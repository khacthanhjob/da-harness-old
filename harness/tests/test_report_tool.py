import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_structure  # noqa: E402
import report_tool  # noqa: E402
from backup import Restore, read_backups  # noqa: E402
from edit_parts import edit, read, with_new_ids  # noqa: E402
from project_config import ProjectConfig  # noqa: E402
from report_draft import draft_of, finish  # noqa: E402
from report_parts import load_parts  # noqa: E402
from test_old_state import make_project  # noqa: E402


class ReportToolTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.report = make_project(self.root)
        self.config = ProjectConfig({"autoReload": False}, self.root)
        patch = mock.patch.object(check_structure, "run_cli", return_value=None)  # quick, and the same everywhere
        patch.start()
        self.addCleanup(patch.stop)

    def run_edit(self, *words, apply=True):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            with draft_of(self.report) as draft:
                edit(draft, list(words))
                code = finish(self.report, draft, "test", self.config, apply)
        return code, out.getvalue()

    def test_preview_writes_nothing(self):
        before = {p: p.read_bytes() for p in self.report.rglob("*") if p.is_file()}
        self.assertEqual(self.run_edit("rename-page", "Page A", "Page B", apply=False)[0], 0)
        self.assertEqual(before, {p: p.read_bytes() for p in self.report.rglob("*") if p.is_file()})

    def test_copied_page_links_to_its_own_visuals(self):
        path = self.report / "definition/pages/p1/page.json"
        page = {**read(path), "visualInteractions": [{"source": "v1", "target": "v2", "type": "NoFilter"}]}
        path.write_text(json.dumps(page))
        self.assertEqual(self.run_edit("copy-page", "page a", "Page B")[0], 0)
        parts = load_parts(self.report)
        copy = next(k for k, n in parts.pages.items() if n == "Page B")
        ids = {v.id for v in parts.visuals if v.page == copy}
        self.assertEqual(len(ids), 2)
        self.assertFalse(ids & {"v1", "v2"})
        self.assertEqual(set(parts.interactions[copy][0]), ids)
        self.assertEqual(read(self.report / "definition/pages/pages.json")["pageOrder"], ["p1", copy])
        with self.assertRaises(ValueError):
            self.run_edit("copy-page", "Page A", "page b")
        store = self.config.output_dir / "backups"
        Restore(self.config, next(iter(read_backups(store)))).apply()
        self.assertEqual([p.name for p in (self.report / "definition/pages").iterdir() if p.is_dir()], ["p1"])

    def test_ids_are_replaced_only_as_a_whole(self):
        self.assertEqual(with_new_ids({"a": "x", "b": ["'x'", "x y"], "x": 1}, {"x": "n"}), {"a": "n", "b": ["'n'", "x y"], "n": 1})

    def test_copied_visual(self):
        self.run_edit("copy-visual", "v1", "Page A", "Page A", "50", "60")
        copy = next(v for v in load_parts(self.report).visuals if v.id not in ("v1", "v2"))
        self.assertEqual(copy.box, (50, 60, 60, 70))

    def test_swap_field(self):
        self.assertEqual(self.run_edit("swap-field", "all", "[Measure A]", "[Measure B]", "v1")[0], 0)
        fields = {v.id: list(v.fields) for v in load_parts(self.report).visuals}
        self.assertEqual(fields, {"v1": ["Table A.Measure B"], "v2": ["Table A.Measure A"]})
        with self.assertRaises(ValueError):
            self.run_edit("swap-field", "all", "[Measure A]", "Table A[Column A]")

    def test_swap_field_repairs_a_deleted_measure(self):
        path = self.report / "definition/pages/p1/visuals/v1/visual.json"
        path.write_text(path.read_text().replace("Measure A", "Gone"))
        with self.assertRaises(ValueError):
            self.run_edit("swap-field", "all", "[Gone]", "[Measure B]")
        self.assertEqual(self.run_edit("swap-field", "all", "Table A[Gone]", "[Measure B]")[0], 0)
        self.assertEqual(list(load_parts(self.report).visuals[0].fields), ["Table A.Measure B"])

    def boxes(self):
        return {v.id: v.box for v in load_parts(self.report).visuals}

    def test_align_and_distribute(self):
        self.run_edit("copy-visual", "v1", "Page A", "Page A", "73", "5")
        third = next(k for k in self.boxes() if k not in ("v1", "v2"))
        self.run_edit("distribute", "Page A", "across", "v1", third, "v2")
        self.assertEqual(self.boxes()["v2"][0], 36.5)
        self.run_edit("align", "Page A", "bottom", "v1", third)
        self.assertEqual(self.boxes()[third], (73, 0, 83, 10))
        for words in (("align", "Page A", "up", "v1", "v2"), ("align", "Page A", "left", "v1", "v1")):
            with self.assertRaises(ValueError):
                self.run_edit(*words)

    def test_copy_format_keeps_the_content(self):
        folder = self.report / "definition/pages/p1/visuals"

        def text(value):
            return {"expr": {"Literal": {"Value": f"'{value}'"}}}

        first, second = read(folder / "v1/visual.json"), read(folder / "v2/visual.json")
        single = {"properties": {"b": 1}, "selector": {"metadata": "Table A.Measure A"}}
        first["visual"].update(objects={"grid": [{"properties": {"a": 1}}, single]},
                               visualContainerObjects={"title": [{"properties": {"text": text("One"), "size": 9}}]})
        own = {"properties": {"b": 2}, "selector": {"metadata": "Table A.Measure A"}}
        second["visual"].update(objects={"grid": [{"properties": {"a": 2}}, own]},
                                visualContainerObjects={"title": [{"properties": {"text": text("Two")}}]})
        (folder / "v1/visual.json").write_text(json.dumps(first))
        (folder / "v2/visual.json").write_text(json.dumps(second))
        self.assertEqual(self.run_edit("copy-format", "Page A", "v1", "Page A", "v2")[0], 0)
        found = read(folder / "v2/visual.json")["visual"]
        self.assertEqual(found["objects"], {"grid": [{"properties": {"a": 1}}, own]})
        self.assertEqual(found["visualContainerObjects"], {"title": [{"properties": {"size": 9, "text": text("Two")}}]})

    def test_order_and_picture(self):
        self.run_edit("order", "Page A", "back", "v2")
        depth = {v.id: v.z for v in load_parts(self.report).visuals}
        self.assertLess(depth["v2"], depth["v1"])
        self.run_edit("order", "Page A", "front", "v2")
        depth = {v.id: v.z for v in load_parts(self.report).visuals}
        self.assertGreater(depth["v2"], depth["v1"])

        picture = self.root / "logo.png"
        picture.write_bytes(b"\x89PNG")
        for _ in range(2):  # the picture itself is kept only once
            self.assertEqual(self.run_edit("add-image", "Page A", str(picture), "0", "20", "30", "10")[0], 0)
        parts = load_parts(self.report)
        self.assertEqual(len(parts.images), 1)
        self.assertEqual(sum(v.type == "image" for v in parts.visuals), 2)
        name = next(iter(parts.images))
        self.assertEqual((self.report / "StaticResources/RegisteredResources" / name).read_bytes(), b"\x89PNG")

    def test_steps_from_a_file(self):
        file = self.root / "steps.txt"
        file.write_text('# note\nedit rename-page "Page A" "Page B"\n\npbir-utils extract-metadata C:\\a\\b.csv\n')
        self.assertEqual(report_tool.steps_of(["steps", str(file)]), [
            ["edit", "rename-page", "Page A", "Page B"], ["pbir-utils", "extract-metadata", "C:\\a\\b.csv"]])
        file.write_text("# nothing\n")
        with self.assertRaises(ValueError):
            report_tool.steps_of(["steps", str(file)])

    def test_a_result_with_broken_links_is_not_written(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            with draft_of(self.report) as draft:
                path = draft / "definition/pages/p1/visuals/v1/visual.json"
                path.write_text(path.read_text().replace("Measure A", "Measure Z"))
                self.assertEqual(finish(self.report, draft, "test", self.config, True), 1)
        self.assertIn("Measure Z", out.getvalue())
        self.assertNotIn("Measure Z", (self.report / "definition/pages/p1/visuals/v1/visual.json").read_text())

    def test_other_spacing_is_no_change(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, draft_of(self.report) as draft:
            path = draft / "definition/pages/p1/visuals/v1/visual.json"
            path.write_text(json.dumps(json.loads(path.read_text())))
            self.assertEqual(finish(self.report, draft, "test", self.config, True), 0)
        self.assertIn("Nothing changed", out.getvalue())

    def test_commands(self):
        command = report_tool.command_for("pbi", ["visual", "list", "--page", "Page A"], self.report)
        self.assertEqual(command[-2:], ["--page", "p1"])
        self.assertEqual(report_tool.command_for("pbi", ["report", "delete-page", "Page A"], self.report)[-1], "p1")
        for tool, words in (("pbi", ["report", "reload"]), ("pbi", ["measure", "create"]), ("pbir-utils", ["ui"]), ("pbir-utils", ["batch-update", "a"]), ("pbi", [])):
            with self.assertRaises(ValueError):
                report_tool.command_for(tool, words, self.report)
        self.assertEqual(report_tool.steps_of(["edit", "a", "then", "pbi", "b"]), [["edit", "a"], ["pbi", "b"]])
        for words in (["edit", "a", "then"], ["ms", "x"]):
            with self.assertRaises(ValueError):
                report_tool.steps_of(words)



class GuideTest(unittest.TestCase):
    def test_parts_in_order_and_only_the_reviewed_text(self):
        texts = {"topic-part-02.md": b"second", "topic.md": b"first"}
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(report_tool, "GUIDES", Path(temp) / "guides"), \
                mock.patch.object(report_tool, "guide_files", return_value={
                    name: report_tool.hashlib.sha256(text).hexdigest() for name, text in texts.items()}), \
                mock.patch.object(report_tool, "fetch", side_effect=lambda url: texts[url.rsplit("/", 1)[1]]) as fetch:
            self.assertEqual(report_tool.guide(), "topic")
            self.assertTrue(report_tool.guide("topic").endswith("first\n\nsecond"))
            report_tool.guide("topic")
            self.assertEqual(fetch.call_count, 2)  # kept for the next time
            (Path(temp) / "guides/topic.md").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                report_tool.guide("topic")
            with self.assertRaisesRegex(ValueError, "no guide"):
                report_tool.guide("other")


if __name__ == "__main__":
    unittest.main()
