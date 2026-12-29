import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HARNESS / "scripts"), str(HARNESS / "hooks"), str(Path(__file__).resolve().parent)]
import check_structure  # noqa: E402
import edit_check  # noqa: E402
from backup import read_backups  # noqa: E402
from test_old_state import make_project  # noqa: E402


class EditCheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.report = make_project(self.root)
        (self.root / "harness.json").write_text("{}")
        self.visual = self.report / "definition/pages/p1/visuals/v1/visual.json"
        self.table = self.root / "A.SemanticModel/definition/tables/Table A.tmdl"
        patch = mock.patch.object(check_structure, "run_cli", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)

    def event(self, name, path):
        return edit_check.handle({"hook_event_name": name, "session_id": "s", "tool_input": {"file_path": str(path)}})

    def test_one_backup_per_session_and_new_errors_only(self):
        for path, old, new in ((self.visual, '"position"', '"place"'), (self.table, "[Measure A]", "[Measure Z]")):
            self.event("PreToolUse", path)
            self.assertEqual(self.event("PostToolUse", path), [])
            path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            self.assertEqual(len(self.event("PostToolUse", path)), 1)
        backups = list(read_backups(self.root / "output/backups").values())
        self.assertEqual(len(backups), 1)
        self.assertEqual(len(backups[0]["files"]), 2)
        self.assertTrue(all(f["before"] != f["after"] for f in backups[0]["files"].values()))

    def test_errors_from_before_the_session_are_not_reported(self):
        self.table.write_text(self.table.read_text(encoding="utf-8") + "\n\tmeasure Old = [Gone]\n", encoding="utf-8")
        self.event("PreToolUse", self.table)
        self.table.write_text(self.table.read_text(encoding="utf-8") + "\n\tmeasure New = 1\n", encoding="utf-8")
        self.assertEqual(self.event("PostToolUse", self.table), [])

    def test_other_files_are_left_alone(self):
        self.assertEqual(self.event("PreToolUse", self.root / "notes.md"), [])
        self.assertFalse((self.root / "output").exists())

    def test_template_calls_the_script(self):
        text = json.loads((HARNESS / "templates/settings.json").read_text())
        self.assertEqual(set(text["hooks"]), {"PreToolUse", "PostToolUse"})


if __name__ == "__main__":
    unittest.main()
