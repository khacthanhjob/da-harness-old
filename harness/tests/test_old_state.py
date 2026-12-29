import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from backup import Backup  # noqa: E402
from old_state import old_report  # noqa: E402
from project_config import ProjectConfig  # noqa: E402
from what_changed import changes  # noqa: E402

PAGE = {"name": "p1", "displayName": "Page A"}


def visual(name, measure="Measure A", x=0):
    ref = {"Measure": {"Expression": {"SourceRef": {"Entity": "Table A"}}, "Property": measure}}
    return {"name": name, "position": {"x": x, "y": 0, "z": 0, "width": 10, "height": 10}, "visual": {
        "visualType": "tableEx", "query": {"queryState": {"Values": {"projections": [
            {"field": ref, "queryRef": f"Table A.{measure}", "nativeQueryRef": measure}]}}}}}


def make_project(root):
    """A .Report with two visuals, and its model next to it."""
    report, model = root / "A.Report", root / "A.SemanticModel"
    files = {
        report / "definition.pbir": {"datasetReference": {"byPath": {"path": "../A.SemanticModel"}}},
        report / "definition/report.json": {}, report / "definition/pages/p1/page.json": PAGE,
        report / "definition/pages/pages.json": {"pageOrder": ["p1"], "activePageName": "p1"},
        report / "definition/pages/p1/visuals/v1/visual.json": visual("v1"),
        report / "definition/pages/p1/visuals/v2/visual.json": visual("v2", x=20),
    }
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    table = model / "definition/tables/Table A.tmdl"
    table.parent.mkdir(parents=True)
    table.write_text("table 'Table A'\n\n\tmeasure 'Measure A' = SUM('Table A'[Column A])\n\t\tlineageTag: x1\n\n"
                     "\tmeasure 'Measure B' = [Measure A] * 2\n\n\tcolumn 'Column A'\n\t\tdataType: int64\n", encoding="utf-8")
    return report


class OldStateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.report = make_project(self.root)
        self.config = ProjectConfig(root=self.root)
        self.table = self.root / "A.SemanticModel/definition/tables/Table A.tmdl"

    def changes_since(self, since):
        with old_report(self.report, since, self.config) as old:
            return changes(old, self.report)

    def test_goes_back_over_several_backups(self):
        path = self.report / "definition/pages/p1/visuals/v1/visual.json"
        ids = []
        for x in (5, 6):
            backup = Backup("test", self.config)
            backup.write(path, json.dumps(visual("v1", x=x)))
            ids.append(backup.folder.name)
        with old_report(self.report, ids[0], self.config) as old:
            self.assertEqual(json.loads((old / path.relative_to(self.report)).read_text())["position"]["x"], 0)
        with old_report(self.report, "latest", self.config) as old:
            self.assertEqual(json.loads((old / path.relative_to(self.report)).read_text())["position"]["x"], 5)
        with self.assertRaises(ValueError):
            self.changes_since("nothing")

    def test_a_commit(self):
        for command in (["init", "-q"], ["add", "."], ["-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "a"]):
            subprocess.run(["git", "-C", str(self.root), *command], check=True)
        self.assertEqual(self.changes_since("HEAD"), [])
        (self.report / "definition/pages/p1/visuals/v2/visual.json").write_text(json.dumps(visual("v2", "Measure B", 40)))
        text = self.table.read_text(encoding="utf-8").replace("x1", "x2").replace("* 2", "* 3")
        self.table.write_text(text, encoding="utf-8")
        found = self.changes_since("HEAD")
        self.assertEqual(len(found), 2)  # not Measure A: only its lineageTag is new
        self.assertIn("new position", found[0])
        self.assertIn("added field Table A.Measure B", found[0])
        self.assertEqual(found[1], "~ measure Table A[Measure B]")


if __name__ == "__main__":
    unittest.main()
