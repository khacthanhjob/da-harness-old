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
        self.assertIn("Không có gì thay đổi", out.getvalue())

    def test_commands(self):
        command = report_tool.command_for("pbi", ["visual", "list", "--page", "Page A"], self.report)
        self.assertEqual(command[-2:], ["--page", "p1"])
        self.assertEqual(report_tool.command_for("pbi", ["report", "delete-page", "Page A"], self.report)[-1], "p1")
        for tool, words in (("pbi", ["report", "reload"]), ("pbi", ["measure", "create"]), ("pbir-utils", ["ui"]), ("pbi", [])):
            with self.assertRaises(ValueError):
                report_tool.command_for(tool, words, self.report)
        self.assertEqual(report_tool.steps_of(["edit", "a", "then", "pbi", "b"]), [["edit", "a"], ["pbi", "b"]])
        for words in (["edit", "a", "then"], ["ms", "x"]):
            with self.assertRaises(ValueError):
                report_tool.steps_of(words)


if __name__ == "__main__":
    unittest.main()
