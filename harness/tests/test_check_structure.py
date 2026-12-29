import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_structure  # noqa: E402
from check_structure import Problem, basic_problems, model_problems, new_problems  # noqa: E402
from test_old_state import make_project, visual  # noqa: E402


class CheckStructureTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.report = make_project(self.root)
        self.table = self.root / "A.SemanticModel/definition/tables/Table A.tmdl"

    def model(self, extra):
        self.table.write_text(self.table.read_text(encoding="utf-8") + extra, encoding="utf-8")
        return [(p.code, p.message) for p in model_problems(self.root / "A.SemanticModel", self.root)]

    def test_a_good_project(self):
        self.assertEqual(basic_problems(self.report), [])
        self.assertEqual(self.model(""), [])

    def test_basic_problems(self):
        pages = self.report / "definition/pages"
        (pages / "p1/visuals/v2/visual.json").write_text(json.dumps(visual("v1")))
        (pages / "p1/visuals/v3").mkdir()
        (pages / "p1/visuals/v3/visual.json").write_text("{")
        (pages / "bad name/visuals/v1").mkdir(parents=True)
        (pages / "bad name/visuals/v1/visual.json").write_text(json.dumps(visual("v1")))
        (pages / "pages.json").write_text(json.dumps({"pageOrder": ["p1", "p9"]}))
        text = "\n".join(p.message for p in basic_problems(self.report))
        for part in ("two visuals named v1", "not valid JSON", "name of a page folder", "has no page.json", "p9"):
            self.assertIn(part, text)

    def test_unknown_names_in_formulas(self):
        found = self.model("\n\tmeasure Bad = [Measure Z] + SUM('Table A'[Column Z]) + COUNTROWS('Table Z')\n")
        self.assertEqual({code for code, _ in found}, {"T2"})
        self.assertEqual(len(found), 3)

    def test_names_a_formula_makes_itself_are_fine(self):
        self.assertEqual(self.model(
            "\n\tmeasure Good = SUMX(ADDCOLUMNS('Table A', \"@x\", 1, \"Own\", 2), [@x] + [Own])"
            " + SUMX(GENERATESERIES(1, 2), [Value]) // [Nothing]\n"), [])

    def test_same_name_twice(self):
        self.assertEqual([c for c, _ in self.model("\n\tmeasure 'measure a' = 1\n")], ["T1"])

    def test_relationship_to_a_missing_column(self):
        file = self.root / "A.SemanticModel/definition/relationships.tmdl"
        file.write_text("relationship r1\n\tfromColumn: 'Table A'.'Column A'\n\ttoColumn: 'Table A'.Gone\n", encoding="utf-8")
        self.assertEqual([c for c, _ in self.model("")], ["T2"])

    def test_a_description_on_a_relationship(self):
        file = self.root / "A.SemanticModel/definition/relationships.tmdl"
        file.write_text("/// Note\nrelationship r1\n\tfromColumn: 'Table A'.'Column A'\n\ttoColumn: 'Table A'.'Column A'\n", encoding="utf-8")
        self.assertEqual([c for c, _ in self.model("")], ["T4"])

    def test_missing_and_undeclared_files(self):
        items = [{"name": "a.png", "path": "a.png", "type": "Image"}]
        packages = [{"name": "RegisteredResources", "type": "RegisteredResources", "items": items}]
        (self.report / "definition/report.json").write_text(json.dumps({"resourcePackages": packages}))
        folder = self.report / "StaticResources/RegisteredResources"
        folder.mkdir(parents=True)
        (folder / "b.png").write_bytes(b"x")
        self.assertEqual([p.level for p in check_structure.resource_problems(self.report, self.root)], ["ERROR", "WARN"])
        (folder / "a.png").write_bytes(b"x")
        (folder / "b.png").unlink()
        self.assertEqual(check_structure.resource_problems(self.report, self.root), [])

    def test_folders_that_power_bi_skips_or_that_are_waiting(self):
        self.assertEqual(check_structure.folder_problems(self.report, self.root), [])
        (self.root / "A.SemanticModel/.pbi").mkdir()
        (self.root / "A.SemanticModel/.pbi/unappliedChanges.json").write_text("{}")
        with mock.patch.object(check_structure, "MAX_PATH", 10):
            found = check_structure.folder_problems(self.report, self.root)
        self.assertEqual([(p.level, p.code) for p in found], [("WARN", "NAME"), ("WARN", "DATA")])

    def test_page_folder_that_power_bi_skips_is_named_once(self):
        for name in ("page a", "trangé"):
            page = self.report / "definition/pages" / name
            page.mkdir()
            (page / "page.json").write_text("{}")
            found = [p for p in check_structure.problems_of(self.report, with_model=False)[0] if p.code == "NAME"]
            self.assertEqual([(p.level, Path(p.file).name) for p in found], [("ERROR", name)])
            (page / "page.json").unlink()
            page.rmdir()

    @unittest.skipUnless(check_structure.shutil.which("git"), "needs git")
    def test_data_that_is_in_git(self):
        folder = self.root / "A.SemanticModel/.pbi"
        folder.mkdir()
        (folder / "cache.abf").write_bytes(b"x")
        for command in (["init", "-q"], ["add", "-A", "-f"]):
            check_structure.subprocess.run(["git", *command], cwd=self.root, check=True)
        found = check_structure.folder_problems(self.report, self.root)
        self.assertEqual([p.code for p in found], ["DATA"])
        self.assertIn("cache.abf", found[0].file)

    def test_a_password_is_found_but_not_shown(self):
        found = self.model('\n\tpartition P = m\n\t\tsource = Web.Contents("u", [Headers=[Password="abcd1234"]])\n')
        self.assertEqual([c for c, _ in found], ["T3"])
        self.assertNotIn("abcd1234", str(found))

    def test_only_new_problems_count(self):
        schema = "PBIR_SCHEMA_VALIDATION_ERROR"
        before = [Problem("ERROR", schema, "a", "x"), Problem("ERROR", "T2", "a", "y")]
        after = [*before, Problem("ERROR", schema, "b", "x"), Problem("ERROR", "T2", "b", "y"), Problem("ERROR", "T2", "a", "y")]
        self.assertEqual(new_problems(before, after), after[3:])

    def test_a_schema_that_was_not_fetched_before_gives_no_news(self):
        before = [Problem("WARN", check_structure.UNREACHABLE, "a", 'Schema "https://x/1.json" could not be fetched')]
        self.assertEqual(new_problems(before, [Problem("ERROR", "PBIR_SCHEMA_VALIDATION_ERROR", "a", "x")]), [])

    def test_theme_names_that_differ_only_in_json_are_fine(self):
        def found(name):
            items = [{"message": f'Theme file "name" is "a" but report.json references "{name}"', "file": ""}]
            answer = {"diagnostics": {"PBIR_THEME_FILE_NAME_MISMATCH": {"severity": "error", "items": items}}}
            with mock.patch.object(check_structure, "run_cli", return_value=answer):
                return len(check_structure.microsoft_problems(self.report))

        self.assertEqual((found("a.json"), found("b.json")), (0, 1))

    def test_microsofts_answer_is_read(self):
        file = str(self.report / "definition/report.json")
        answer = {"diagnostics": {"CODE": {"severity": "error", "items": [{"message": f"Wrong: {file}", "file": file}]}}}
        with mock.patch.object(check_structure, "run_cli", return_value=answer):
            self.assertEqual(check_structure.microsoft_problems(self.report),
                             [Problem("ERROR", "CODE", "A.Report/definition/report.json", "Wrong")])
        with mock.patch.object(check_structure, "run_cli", return_value=None):
            self.assertIsNone(check_structure.microsoft_problems(self.report))


if __name__ == "__main__":
    unittest.main()
