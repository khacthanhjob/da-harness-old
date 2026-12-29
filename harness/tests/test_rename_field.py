import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import rename_field  # noqa: E402
from tmdl import read_text  # noqa: E402

TABLE_A = """table 'Table A'

\tmeasure 'Measure A' = SUM('Table A'[Column A])
\t\tformatString: #,0

\tmeasure 'Measure A PY' = CALCULATE([Measure A], ALL('Table A')) // [Measure A] stays

\tmeasure 'Text A' = "[Measure A] " & [Measure A]

\tcolumn 'Column A'
\t\tdataType: int64
\t\tsortByColumn: Key
\t\tsourceColumn: Column A

\tcolumn Key
\t\tdataType: int64
\t\tsourceColumn: Key

\tpartition 'Table A' = m
\t\tmode: import
\t\tsource = let Source = 1 in Source
"""
TABLE_B = """table 'Table B'

\tcolumn Key
\t\tdataType: int64
\t\tisNameInferred
\t\tsourceColumn: [Key]

\tpartition 'Table B' = calculated
\t\tmode: import
\t\tsource = SELECTCOLUMNS('Table A', "Key", 'Table A'[Key])
"""
RELATION = "relationship r1\n\tfromColumn: 'Table A'.Key\n\ttoColumn: 'Table B'.Key\n"


def measure(name, table="Table A"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


VISUAL = {
    "name": "v1", "position": {"x": 0, "y": 0, "z": 0, "width": 1, "height": 1},
    "visual": {
        "visualType": "tableEx",
        "query": {"queryState": {"Values": {"projections": [
            {"field": measure(name), "queryRef": f"Table A.{name}", "nativeQueryRef": name}
            for name in ("Measure A", "Measure A PY")]}}},
        "objects": {"columnWidth": [{"properties": {}, "selector": {"metadata": "Table A.Measure A"}}]},
        "visualContainerObjects": {"title": [{"properties": {"text": {"expr": {"Literal": {"Value": "'Measure A'"}}}}}]},
    },
}
EXTENSION = {"name": "extension", "entities": [{"name": "Table A", "measures": [
    {"name": "Own", "expression": "[Measure A] * 2",
     "references": {"measures": [{"entity": "Table A", "name": "Measure A"}]}}]}]}


class RenameTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.root = Path(folder.name).resolve()
        os.chdir(self.root)
        self.write("harness.json", json.dumps({"autoReload": False, "lowerIsBetter": ["Measure A"]}))
        self.write("A.SemanticModel/definition/tables/Table A.tmdl", TABLE_A.replace("\n", "\r\n"))
        self.write("A.SemanticModel/definition/tables/Table B.tmdl", "\ufeff" + TABLE_B)
        self.write("A.SemanticModel/definition/relationships.tmdl", RELATION)
        self.write("A.Report/definition.pbir", json.dumps({"datasetReference": {"byPath": {"path": "../A.SemanticModel"}}}))
        self.write("A.Report/definition/report.json", "{}")
        self.write("A.Report/definition/reportExtensions.json", json.dumps(EXTENSION))
        self.write("A.Report/definition/pages/p1/page.json", json.dumps({"name": "p1", "displayName": "Page A"}))
        self.write("A.Report/definition/pages/p1/visuals/v1/visual.json", json.dumps(VISUAL))

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def files(self):
        return {p.relative_to(self.root).as_posix(): read_text(p) for p in self.root.glob("A.*/**/*") if p.is_file()}

    def run_tool(self, *renames, apply=True):
        args = [part for old, new in renames for part in ("--rename", old, new)]
        self.printed = []
        with mock.patch.object(sys, "argv", ["rename_field.py", "A.Report", *args, *(["--apply"] if apply else [])]), \
                mock.patch("builtins.print", lambda *a, **k: self.printed.append(" ".join(map(str, a)))):
            return rename_field.main()

    def table(self, name="Table A"):
        return self.files()[f"A.SemanticModel/definition/tables/{name}.tmdl"]

    def visual(self):
        return json.loads(self.files()["A.Report/definition/pages/p1/visuals/v1/visual.json"])

    def test_preview_writes_nothing(self):
        before = self.files()
        self.assertEqual(self.run_tool(("[Measure A]", "Measure Z"), apply=False), 0)
        self.assertEqual(self.files(), before)
        self.assertTrue(any("lowerIsBetter" in line for line in self.printed))

    def test_measure_everywhere_but_not_in_longer_names_or_text(self):
        self.assertEqual(self.run_tool(("[Measure A]", "Measure Z")), 0)
        expected = TABLE_A.replace("measure 'Measure A' =", "measure 'Measure Z' =") \
            .replace("CALCULATE([Measure A]", "CALCULATE([Measure Z]").replace("& [Measure A]", "& [Measure Z]")
        self.assertEqual(self.table(), expected.replace("\n", "\r\n"))
        visual = self.visual()["visual"]
        first, second = visual["query"]["queryState"]["Values"]["projections"]
        self.assertEqual((first["field"], first["queryRef"], first["nativeQueryRef"]),
                         (measure("Measure Z"), "Table A.Measure Z", "Measure Z"))
        self.assertEqual(second["queryRef"], "Table A.Measure A PY")
        self.assertEqual(visual["objects"]["columnWidth"][0]["selector"]["metadata"], "Table A.Measure Z")
        self.assertEqual(visual["visualContainerObjects"], VISUAL["visual"]["visualContainerObjects"])
        own = json.loads(self.files()["A.Report/definition/reportExtensions.json"])["entities"][0]["measures"][0]
        self.assertEqual(own["expression"], "[Measure Z] * 2")
        self.assertEqual(own["references"]["measures"][0]["name"], "Measure Z")

    def test_names_used_inside_a_visual_calculation_stay(self):
        visual = json.loads(json.dumps(VISUAL))
        visual["visual"]["query"]["queryState"]["Values"]["projections"].append(
            {"field": {"NativeVisualCalculation": {"Language": "dax", "Expression": "[Measure A] * 2", "Name": "Own"}},
             "queryRef": "select", "nativeQueryRef": "Own"})
        self.write("A.Report/definition/pages/p1/visuals/v1/visual.json", json.dumps(visual))
        self.assertEqual(self.run_tool(("[Measure A]", "Measure Z")), 0)
        first = self.visual()["visual"]["query"]["queryState"]["Values"]["projections"][0]
        self.assertEqual((first["queryRef"], first["nativeQueryRef"]), ("Table A.Measure Z", "Measure A"))

    def test_column_keeps_its_source_and_line_ends(self):
        self.assertEqual(self.run_tool(("Table A[Column A]", "Column Z")), 0)
        self.assertIn("column 'Column Z'\r\n", self.table())
        self.assertIn("sourceColumn: Column A\r\n", self.table())
        self.assertIn("SUM('Table A'[Column Z])", self.table())
        self.assertNotIn("\n", self.table().replace("\r\n", ""))

    def test_sort_column_and_relationship(self):
        self.assertEqual(self.run_tool(("Table A[Key]", "Key Z")), 0)
        self.assertIn("sortByColumn: 'Key Z'", self.table())
        self.assertIn("'Table A'[Key Z]", self.table("Table B"))
        self.assertIn("fromColumn: 'Table A'.'Key Z'", self.files()["A.SemanticModel/definition/relationships.tmdl"])
        self.assertIn("toColumn: 'Table B'.Key\n", self.files()["A.SemanticModel/definition/relationships.tmdl"])

    def test_column_of_a_calculated_table_gets_its_own_name(self):
        self.assertEqual(self.run_tool(("Table B[Key]", "Key Z")), 0)
        text = self.table("Table B")
        self.assertTrue(text.startswith("\ufeff"))
        self.assertIn("column 'Key Z'", text)
        self.assertNotIn("isNameInferred", text)
        self.assertIn("sourceColumn: [Key]", text)
        self.assertIn('"Key", \'Table A\'[Key]', text)

    def test_table_moves_its_file_and_undo_brings_all_back(self):
        from backup import Restore, pick
        from project_config import load_config
        before = self.files()
        self.assertEqual(self.run_tool(("Table A", "Table Z"), ("[Measure A]", "Measure Z")), 0)
        self.assertNotIn("A.SemanticModel/definition/tables/Table A.tmdl", self.files())
        self.assertIn("SUM('Table Z'[Column A])", self.table("Table Z"))
        self.assertIn("Table Z.Measure Z", json.dumps(self.visual()))
        self.assertNotIn("Table A", json.dumps(self.visual()))
        config = load_config()
        Restore(config, pick(config.output_dir / "backups", None)).apply()
        self.assertEqual(self.files(), before)

    def test_ambiguous_name_stops_everything(self):
        self.write("A.SemanticModel/definition/tables/Table C.tmdl",
                   "table 'Table C'\n\n\tmeasure 'Measure C' = SUMX(ADDCOLUMNS('Table A', \"Measure A\", 1), [Measure A])\n")
        before = self.files()
        self.assertEqual(self.run_tool(("[Measure A]", "Measure Z")), 2)
        self.assertIn("Measure C", " ".join(self.printed))
        self.assertEqual(self.files(), before)

    def test_refuses_unknown_and_taken_names(self):
        for old, new in (("[Gone]", "X"), ("[Column A]", "X"), ("Table A[Gone]", "X"), ("Gone", "X"),
                         ("[Measure A]", "Text A"), ("Table A[Key]", "Column A"), ("Table A", "table b"), ("[Measure A]", " ")):
            self.assertEqual(self.run_tool((old, new)), 2, (old, new))


if __name__ == "__main__":
    unittest.main()
