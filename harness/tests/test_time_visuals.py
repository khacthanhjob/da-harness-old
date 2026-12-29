import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import time_visuals  # noqa: E402
from report_parts import ReportParts, VisualPart  # noqa: E402
from time_visuals import Query, queries_of, query_of  # noqa: E402

SOURCE = {"SourceRef": {"Entity": "Table A"}}
MEASURE = {"Measure": {"Expression": SOURCE, "Property": "Measure A"}}
COLUMN = {"Column": {"Expression": SOURCE, "Property": "Column A"}}


def dax(*nodes, own=frozenset(), levels=None, **extra):
    visual = VisualPart("v1", "p1", "tableEx", fields={str(i): n for i, n in enumerate(nodes)}, **extra)
    return query_of(visual, own, levels or {})


class TimeVisualsTest(unittest.TestCase):
    def test_columns_and_values(self):
        total = {"Aggregation": {"Expression": COLUMN, "Function": 0}}
        self.assertEqual(
            dax(COLUMN, total, MEASURE).dax,
            "EVALUATE TOPN(501, SUMMARIZECOLUMNS('Table A'[Column A], \"v0\", SUM('Table A'[Column A]), \"v1\", [Measure A]))")

    def test_only_values(self):
        self.assertEqual(dax(MEASURE).dax, 'EVALUATE ROW("v0", [Measure A])')

    def test_measures_of_the_formatting_count_once(self):
        objects = {"values": [{"properties": {"fontColor": MEASURE}}, {"properties": {
            "backColor": {"Measure": {"Expression": SOURCE, "Property": "Measure B"}}}}]}
        self.assertEqual(dax(MEASURE, objects=objects).dax, 'EVALUATE ROW("v0", [Measure A], "v1", [Measure B])')

    def test_hierarchy_level(self):
        node = {"HierarchyLevel": {"Expression": {"Hierarchy": {"Expression": SOURCE, "Hierarchy": "H"}}, "Level": "L"}}
        self.assertIn("'Table A'[Column B]", dax(node, levels={("table a", "h", "l"): "Column B"}).dax)
        self.assertEqual(dax(node).skipped, ["0"])

    def test_measure_of_the_report_is_skipped(self):
        query = dax(MEASURE, own={("table a", "measure a")})
        self.assertEqual((query.dax, query.skipped), ("", ["Measure A"]))

    def test_visuals_without_data_and_hidden_ones_are_left_out(self):
        parts = ReportParts(pages={"p1": "Page A"}, visuals=[
            VisualPart("a", "p1", "shape"), VisualPart("b", "p1", "card", hidden=True, fields={"x": MEASURE}),
            VisualPart("c", "p1", "card", fields={"x": MEASURE})])
        self.assertEqual([q.visual.id for q in queries_of(parts, {}, "page a")], ["c"])
        with self.assertRaises(ValueError):
            queries_of(parts, {}, "Page Z")

    def test_one_failing_query_does_not_stop_the_others(self):
        def query_rows(client, text):
            if "bad" in text:
                raise RuntimeError("wrong")
            return []

        class Client:
            def call_tool(self, *args):
                raise RuntimeError("read-only")

        original = time_visuals.query_rows
        self.addCleanup(setattr, time_visuals, "query_rows", original)
        time_visuals.query_rows = query_rows
        queries = [Query(None, "bad"), Query(None, "good")]
        self.assertFalse(time_visuals.measure(Client(), queries, 1))  # the cache could not be cleared
        self.assertEqual(queries[0].error, "wrong")
        self.assertIsNotNone(queries[1].ms)


if __name__ == "__main__":
    unittest.main()
