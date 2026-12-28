import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from pair_columns import Model, column_pairs, pair_columns  # noqa: E402


def measure(name, expression, format_string="#,0"):
    return {"name": name, "expression": expression, "formatString": format_string}


MODEL = Model({"tables": [], "columns": [], "measures": [
    measure("A", "SUM(t[x])"), measure("B", "SUM(t[x])"),
    measure("A PY", "LastYear([A])"),
    measure("A %", "DIVIDE([A] - [A PY], [A PY])", "0.0%"),
    measure("Ratio", "DIVIDE([A], [B])", "0.0%"),
]})


def column(name, kind="Measure"):
    return {"queryRef": f"t.{name}", "field": {kind: {"Property": name}}}


def table(*columns, kind="pivotTable", **objects):
    return {"visualType": kind, "objects": objects, "query": {"queryState": {"Values": {"projections": list(columns)}}}}


SHARE = {"queryRef": "share", "field": {"Arithmetic": {
    "Left": {"Measure": {"Property": "A"}}, "Right": {"ScopedEval": {"Expression": {"Measure": {"Property": "A"}}}}}}}


class PairColumnsTest(unittest.TestCase):
    def pairs(self, *columns):
        return list(column_pairs(table(*columns), MODEL))

    def test_only_a_percentage_of_the_measure_before_it_is_a_companion(self):
        self.assertEqual(self.pairs(column("A"), SHARE, column("A %"), column("B")), [("t.A", ["share", "t.A %"])])
        self.assertEqual(self.pairs(column("B"), column("A %")), [])
        self.assertEqual(self.pairs(column("A"), column("Ratio")), [])  # a metric of its own
        self.assertEqual(self.pairs(column("A"), column("A PY")), [])  # not a percentage
        self.assertEqual(self.pairs(column("A"), column("B"), column("A %")), [])
        self.assertEqual(self.pairs(column("x", "Column"), column("A")), [])

    def test_only_a_matrix_gets_the_setting_for_subtotals(self):
        for kind, expected in (("pivotTable", True), ("tableEx", False)):
            visual = table(column("A"), column("A %"), kind=kind)
            pair_columns(visual, MODEL, 64)
            for item in visual["objects"]["columnFormatting"]:
                self.assertEqual("styleSubtotals" in item["properties"], expected, kind)

    def test_a_date_measure_does_not_stop_a_companion(self):
        model = Model({
            "tables": [{"name": "Calendar"}],
            "columns": [{"tableName": "Calendar", "name": "Day", "dataType": "DateTime"},
                        {"tableName": "t", "name": "Sold on", "dataType": "DateTime"},
                        {"tableName": "t", "name": "x", "dataType": "Int64"}],
            "measures": [
                measure("A", "SUM(t[x])"), measure("B", "COUNTROWS(t)"),
                {**measure("Last", "MAX(t[Sold on])"), "dataType": "DateTime"},
                measure("A ToDate", "CALCULATE([A], FILTER(SAMEPERIODLASTYEAR(Calendar[Day]), Calendar[Day] <= [Last]))"),
                measure("A % ToDate", "DIVIDE([A] - [A ToDate], [A ToDate])", "0.0%"),
                measure("A best", "DIVIDE([A], MAXX(ALLSELECTED(t[x]), [A]))", "0.0%"),
                measure("A to last day", "DIVIDE([A], CALCULATE([A], Calendar[Day] = MAX(Calendar[Day])))", "0.0%"),
                measure("Pass", "DIVIDE(SUM(t[passed]), [A])", "0.0%"),
                measure("Pass X", "DIVIDE(SUMX(FILTER(t, t[x] > 0), t[passed]), [A])", "0.0%"),
                measure("Pass rows", "DIVIDE([A], COUNTROWS(t))", "0.0%"),
                measure("Pass %", "DIVIDE([Pass], CALCULATE([Pass], ALL(t)))", "0.0%"),
                measure("A over B", "DIVIDE([A], [B])", "0.0%"),
            ]})

        def paired(name):
            return bool(list(column_pairs(table(column("A"), column(name)), model)))

        for name in ("A % ToDate", "A best", "A to last day"):
            self.assertTrue(paired(name), name)
        # These have data of their own next to the measure before them: metrics in their own right.
        for name in ("Pass", "Pass X", "Pass rows", "Pass %", "A over B"):
            self.assertFalse(paired(name), name)
        self.assertTrue(list(column_pairs(table(column("Pass"), column("Pass %")), model)))

    def test_format_keeps_other_settings_and_is_stable(self):
        units = {"properties": {"labelDisplayUnits": {"expr": {"Literal": {"Value": "1000000D"}}}},
                 "selector": {"metadata": "t.A"}}
        visual = table(column("A"), column("A %"), column("B"), columnFormatting=[units])
        self.assertEqual(pair_columns(visual, MODEL, 64), {"t.A", "t.A %"})
        formats = {i["selector"]["metadata"]: i["properties"] for i in visual["objects"]["columnFormatting"]}
        self.assertEqual(set(formats), {"t.A", "t.A %"})
        self.assertIn("labelDisplayUnits", formats["t.A"])
        self.assertEqual(formats["t.A"]["alignment"]["expr"]["Literal"]["Value"], "'Right'")
        self.assertEqual(formats["t.A %"]["alignment"]["expr"]["Literal"]["Value"], "'Left'")
        self.assertIn("styleTotal", formats["t.A %"])
        self.assertEqual([i["selector"]["metadata"] for i in visual["objects"]["columnWidth"]], ["t.A %"])
        before = copy.deepcopy(visual)
        self.assertEqual(pair_columns(visual, MODEL, 64), set())
        self.assertEqual(visual, before)

    def test_companion_shares_the_color_of_its_measure(self):
        def fill(name, low, high):
            color = {k: {"color": {"Literal": {"Value": v}}} for k, v in (("min", low), ("max", high))}
            return {"properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
                "Input": column(name)["field"], "FillRule": {"linearGradient2": color}}}}}}},
                "selector": {"data": ["rows"], "metadata": f"t.{name}"}}

        rule = {"properties": {"backColor": {"solid": {"color": {"expr": {"Measure": {"Property": "Color"}}}}}},
                "selector": {"data": ["rows"], "metadata": "share"}}
        visual = table(column("A"), column("A %"), SHARE, column("B"),
                       values=[fill("A", "low", "high"), fill("B", "x", "y"), copy.deepcopy(rule)])
        before = copy.deepcopy(visual["objects"]["values"])
        pair_columns(visual, MODEL, 64)
        values = {i["selector"]["metadata"]: i for i in visual["objects"]["values"]}
        self.assertEqual([values["t.A"], values["t.B"], values["share"]], before)
        shared = values["t.A %"]["properties"]["backColor"]["solid"]["color"]["expr"]["FillRule"]
        self.assertEqual(shared["Input"], column("A %")["field"])
        self.assertEqual(shared["FillRule"]["linearGradient2"]["max"]["color"]["Literal"]["Value"], "high")
        self.assertEqual(pair_columns(visual, MODEL, 64), set())

    def test_other_visuals_stay_as_they_are(self):
        visual = table(column("A"), column("A %"), kind="lineChart")
        self.assertEqual(pair_columns(visual, MODEL, 64), set())
        self.assertEqual(visual["objects"], {})


if __name__ == "__main__":
    unittest.main()
