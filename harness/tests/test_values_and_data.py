import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_data  # noqa: E402
from check_card_values import query_rows  # noqa: E402
from compare_values import LIMIT, check_known, differing, export, read_known, report_differences, totals, users_of, visual_rows  # noqa: E402
from report_parts import load_parts  # noqa: E402
from report_summary import summary, unused_columns, used_in_model  # noqa: E402
from test_old_state import make_project  # noqa: E402
from what_changed import live_changes  # noqa: E402

RELATIONS = """relationship r1
\tfromColumn: 'Table A'.Day
\ttoColumn: Date.Day

relationship r2
\tfromColumn: 'Table A'.Day
\ttoColumn: LocalDateTable_1.Date
"""


class CompareValuesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.report = make_project(Path(folder.name).resolve())
        self.model = self.report.with_name("A.SemanticModel")

    def test_one_bad_measure_does_not_hide_the_others(self):
        def query(dax):
            if "[Bad]" in dax:
                raise RuntimeError("wrong")
            return [{"[v0]": 5}]

        self.assertEqual(totals(["Good", "Bad"], query), {"Good": 5, "Bad": {"error": "wrong"}})

    def test_visuals_with_the_same_query_are_asked_once(self):
        found = visual_rows(self.report, self.model, lambda dax: [{"[v0]": 1}])
        self.assertEqual(len(found), 1)

    def test_differences(self):
        rows = [{"T[c]": "a", "[v0]": 1.0, "[v1]": 2}, {"T[c]": "b", "[v0]": 1, "[v1]": 3}]
        self.assertEqual(differing(rows, [rows[1], {**rows[0], "[v0]": 1.0 + 1e-13}]), set())
        self.assertEqual(differing(rows, [rows[0], {**rows[1], "[v1]": 4}]), {"v1"})
        self.assertEqual(differing(rows, rows[:1]), {"rows"})

    def test_expected_measures_include_those_that_use_them(self):
        self.assertEqual(users_of({"measure a"}, self.model), {"measure a", "measure b"})
        with self.assertRaises(ValueError):
            users_of({"measure z"}, self.model)

    def test_only_unexpected_differences_count(self):
        dax = 'EVALUATE ROW("v0", [Measure A])'
        old = {"measures": {"Measure A": 1, "Measure B": 2}, "visuals": {dax: {"place": "x", "rows": [{"[v0]": 1}]}}}
        new = {"measures": {"Measure A": 3, "Measure B": 4}, "visuals": {dax: {"place": "x", "rows": [{"[v0]": 3}]}}}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report_differences(old, old, set()), 0)
            self.assertEqual(report_differences(old, new, {"measure a"}), 1)
            self.assertEqual(report_differences(old, new, set()), 3)

    def test_summary(self):
        lines = summary(load_parts(self.report))
        self.assertIn("## Page A (2 visuals)", lines[0])
        self.assertIn("Table A.Measure A", lines[1])
        self.assertEqual(summary(load_parts(self.report), field="Column Z"), [])


    def test_export_and_known_numbers(self):
        dax = 'EVALUATE ROW("v0", [Measure A])'
        folder = self.report.parent / "out"
        item = {"place": "Page A / table", "rows": [{"T[c]": "a", "[v0]": 1}]}
        self.assertEqual(export({dax: item, "x": {"place": "y", "error": "z"}}, ["Measure A"], folder), 1)
        file = next(folder.iterdir())
        self.assertEqual(file.read_text(encoding="utf-8-sig").split(), ["T[c],Measure", "A", "a,1"])

        file = self.report.parent / "known.csv"
        file.write_text("measure,filter,value\n[Measure A],T[c] = 1;;T[d] = 2,1.2\nMeasure A,,5\n", encoding="utf-8")
        asked = []

        def query(text):
            asked.append(text)
            return [{"[v]": 1.2499}]

        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check_known(read_known(file), query), 1)
        self.assertEqual(asked[0], 'EVALUATE ROW("v", CALCULATE([Measure A], T[c] = 1, T[d] = 2))')
        self.assertIn("expected 5", out.getvalue())

    def test_unused_columns(self):
        table = self.model / "definition/tables/Table A.tmdl"
        extra = "".join(f"\n\tcolumn {n}\n\t\tdataType: string\n" for n in ("Unused", "Sorted", "Order", "Shown"))
        text = (table.read_text(encoding="utf-8") + extra).replace("column Sorted\n", "column Sorted\n\t\tsortByColumn: Order\n")
        table.write_text(text + "\n\tmeasure M = MAX('Table A'[Shown])\n", encoding="utf-8")
        self.assertEqual(unused_columns([load_parts(self.report)], self.model), ["Table A[Unused]", "Table A[Sorted]"])

    def test_where_the_model_uses_a_field(self):
        file = self.model / "definition/relationships.tmdl"
        file.write_text("relationship r1\n\tfromColumn: 'Table A'.'Column A'\n\ttoColumn: B.C\n", encoding="utf-8")
        self.assertEqual(used_in_model(self.model, "column a"), ["measure Measure A: Column A", "relationship 'Table A'.'Column A' - B.C"])
        self.assertEqual(used_in_model(self.model, "Measure A"), ["measure Measure B: Measure A"])

    def test_the_open_model_against_the_files(self):
        live = self.report.parent / "live"
        shutil.copytree(self.model / "definition", live)
        table = live / "tables/Table A.tmdl"
        table.write_text(table.read_text(encoding="utf-8").replace("SUM('Table A'", "SUM( 'Table A'"), encoding="utf-8")
        self.assertEqual(live_changes(live, self.model), [])
        table.write_text(table.read_text(encoding="utf-8").replace("* 2", "* 3"), encoding="utf-8")
        self.assertEqual(live_changes(live, self.model), ["different formula: measure Measure B"])


class CheckDataTest(unittest.TestCase):
    def test_every_row_is_asked_for(self):
        class Client:
            def call_tool(self, name, arguments):
                self.request = arguments["request"]
                return {"data": {"rows": []}}

        client = Client()
        query_rows(client, "EVALUATE T")
        self.assertGreater(client.request["maxRows"], LIMIT)
        self.assertNotIn("impersonation", client.request)
        query_rows(client, "EVALUATE T", "Role A")
        self.assertEqual(client.request["impersonation"], {"roles": ["Role A"]})

    def test_roles(self):
        class Client:
            def __init__(self, answer):
                self.answer = answer

            def call_tool(self, name, arguments):
                return self.answer
        self.assertEqual(check_data.roles_in(Client({"data": [{"name": "Role A"}]})), ["Role A"])
        self.assertEqual(check_data.roles_in(Client({"data": []})), [])
        with self.assertRaises(RuntimeError):  # not the same as a model without roles
            check_data.roles_in(Client("no answer"))
        rows = {"": 9, "Part": 4, "All": 9, "None": None}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            odd = check_data.check_roles(["Part", "All", "None"], ["T"], lambda dax, role: [{"[t0]": rows[role]}])
        self.assertEqual(odd, 2)
        self.assertIn("Part: T 4/9", out.getvalue())

    def test_profile(self):
        texts = {Path("a.tmdl"): "table T\n\n\tcolumn A\n\t\tdataType: int64\n\n\tcolumn B\n\t\tdataType: boolean\n"}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            row = {"[rows]": 1200, "[d0]": 3, "[b0]": 1, "[a0]": 0, "[z0]": 9, "[d1]": 2}
            self.assertEqual(check_data.print_profile(texts, ["t"], lambda dax: [row]), 0)
        self.assertIn("T: 1,200 rows", out.getvalue())
        self.assertIn("A: 3 different values, 1 blank, from 0 to 9", out.getvalue())
        self.assertNotIn("MIN('T'[B])", check_data.profile_dax("T", {"B": "boolean"}))

    def checks(self, deep=False):
        texts = {Path("relationships.tmdl"): RELATIONS, Path("Date.tmdl"): "table Date\n\n\tcolumn Day\n\t\tdataType: dateTime\n",
                 Path("a.tmdl"): "table 'Table A'\n\n\tcolumn Day\n\t\tdataType: dateTime\n",
                 Path("l.tmdl"): "table LocalDateTable_1\n"}
        return check_data.checks_of(*check_data.read_model(texts), deep)

    def test_checks(self):
        self.assertEqual([c.code for c in self.checks()], ["D1", "D2", "D3", "D4", "D4"])
        self.assertEqual([c.code for c in self.checks(True)][-1], "D5")

    def test_results(self):
        def query(dax):
            if "ISEMPTY" in dax:
                return [{"[n]": None}]
            if "DATEDIFF" in dax:
                raise RuntimeError("wrong")
            return [{"[n]": 2, "[example]": "x, y"}] if "EXCEPT" in dax else [{"[n]": 0}]

        found, failed = check_data.run(self.checks(), query)
        self.assertEqual(found, ["D1 Table A[Day] -> Date[Day]: 2 values that the other table does not have, for example x, y"])
        self.assertEqual(len(failed), 1)


if __name__ == "__main__":
    unittest.main()
