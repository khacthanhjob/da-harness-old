import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from check_links import check_links  # noqa: E402
from report_parts import Bookmark, ReportParts, VisualPart  # noqa: E402
from tmdl import Table  # noqa: E402


def field(kind, table, name):
    return {kind: {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def text(value):
    return {"expr": {"Literal": {"Value": f"'{value}'"}}}


def names():
    return {"table a": Table("Table A", columns={"column a": "Column A"}, measures={"measure a": "Measure A"}, hierarchies={}),
            "table b": Table("Table B", columns={}, measures={"measure b": "Measure B"}, hierarchies={})}


def codes(parts):
    return {code: items for _, code, _, items in check_links(parts, names())}


def report(*visuals, **extra):
    return ReportParts(pages={"p1": "Page A"}, visuals=list(visuals), **extra)


class CheckLinksTest(unittest.TestCase):
    def test_a_sound_report_has_no_findings(self):
        fields = {"Table A.Measure A": field("Measure", "Table A", "Measure A"),
                  "Table A.Column A": field("Column", "Table A", "Column A")}
        self.assertEqual(codes(report(VisualPart("v1", "p1", "lineChart", fields=fields))), {})

    def test_missing_fields_are_broken(self):
        fields = {"x": field("Column", "Table A", "Gone"), "y": field("Measure", "Table A", "Measure B")}
        found = codes(report(VisualPart("v1", "p1", "lineChart", fields=fields)))
        self.assertEqual(set(found), {"R1"})
        self.assertIn("the measure is in table Table B", " ".join(found["R1"]))

    def test_empty_filter_is_only_a_leftover(self):
        gone = field("Column", "Table A", "Gone")
        idle = VisualPart("v1", "p1", "lineChart", filters=[{"field": gone}])
        active = VisualPart("v1", "p1", "lineChart", filters=[{"field": gone, "filter": {"Where": []}}])
        self.assertEqual(set(codes(report(idle))), {"S1"})
        self.assertEqual(set(codes(report(active))), {"R1"})

    def test_formatting_of_a_removed_field(self):
        objects = {"columnWidth": [{"properties": {}, "selector": {"metadata": "Table A.Gone"}}]}
        self.assertEqual(set(codes(report(VisualPart("v1", "p1", "tableEx", objects=objects)))), {"U3"})

    def test_pages(self):
        fields = {"Table A.Measure A": field("Measure", "Table A", "Measure A")}
        first = VisualPart("v1", "p1", "card", fields=fields)
        parts = report(first, VisualPart("v2", "p1", "card", fields=fields, keeps_empty=True),
                       VisualPart("v3", "p1", "card", fields=fields, hidden=True),
                       page_types={"p1": "Tooltip"}, first_page="p1")
        self.assertEqual(set(codes(parts)) - {"U2"}, {"P1", "P4", "P5"})
        parts = report(first, page_types={"p1": "Tooltip"}, first_page="p1", hidden_pages={"p1"})
        self.assertEqual(set(codes(parts)), {"P2"})

    def test_measure_of_the_report_itself(self):
        visual = VisualPart("v1", "p1", "card", fields={"x": field("Measure", "Table A", "Own")})
        self.assertEqual(codes(report(visual, own_measures={("table a", "own")})), {})

    def button(self, **link):
        return VisualPart("b1", "p1", "actionButton",
                          containers={"visualLink": [{"properties": {k: text(v) for k, v in link.items()}}]})

    def test_button_without_its_target(self):
        self.assertEqual(set(codes(report(self.button(type="PageNavigation", navigationSection="gone")))), {"R2"})
        self.assertEqual(set(codes(report(self.button(type="Bookmark", bookmark="gone")))), {"R2"})
        self.assertEqual(codes(report(self.button(type="PageNavigation", navigationSection="p1"))), {})

    def test_broken_bookmark_counts_only_when_used(self):
        bookmark = Bookmark("m1", "Bookmark A", {"activeSection": "gone"}, {})
        self.assertEqual(set(codes(report(bookmarks=[bookmark]))), {"S2", "P3"})
        used = report(self.button(type="Bookmark", bookmark="m1"), bookmarks=[bookmark])
        self.assertEqual(set(codes(used)), {"R3"})

    def test_hidden_visual_that_a_bookmark_shows(self):
        hidden = VisualPart("v1", "p1", "card", hidden=True)
        self.assertEqual(set(codes(report(hidden))), {"U2"})
        state = {"activeSection": "p1", "sections": {"p1": {"visualContainers": {"v1": {"singleVisual": {}}}}}}
        self.assertEqual(codes(report(hidden, bookmarks=[Bookmark("m1", "Bookmark A", state, {})])), {})

    def test_unused_parts_and_old_interactions(self):
        found = codes(report(custom_visuals={"customA"}, images={"a.png"}, interactions={"p1": [("v1", "v2")]}))
        self.assertEqual(set(found), {"U1", "U4", "S2", "P3"})

    def test_without_a_model_only_links_are_checked(self):
        visual = VisualPart("v1", "p1", "card", fields={"x": field("Measure", "Table A", "Gone")})
        self.assertEqual(check_links(report(visual), None), [])


if __name__ == "__main__":
    unittest.main()
