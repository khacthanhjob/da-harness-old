import contextlib
import io
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from check_model import check_card_rows, with_real_mains  # noqa: E402
from build_card import add_card, parse_origin, plan_cards  # noqa: E402
from card_layout import RIGHT, arrange, grid_of, group_problem, side_problem, side_waste, sub_position, tile_of  # noqa: E402
from project_config import ProjectConfig  # noqa: E402
from report_refs import ReportRefs, load_refs  # noqa: E402

CONFIG = ProjectConfig({"language": "en", "cardPeriods": ["PY", "YoY ToDate"], "maxDateMeasure": "Last", "lowerIsBetter": ["metric b"]})


def new_model():
    return {
        "tables": [], "columns": [],
        "measures": [{"name": n, "tableName": "KPI", "expression": "1"} for n in ("Metric A", "Metric B", "Last")],
    }


def make_plan(model, config=CONFIG):
    plan = plan_cards(model, ["Metric A", "Metric B"], config["cardPeriods"], config)
    plan["originTables"] = {m["name"].lower(): m["tableName"] for m in model["measures"]}
    return plan


class PlanTest(unittest.TestCase):
    def test_titles_are_shared(self):
        names = [m["name"] for m in make_plan(new_model())["measures"]]
        self.assertEqual(len(names), len(set(names)))
        # 2 measures x (2 periods x 6 own layers + 1 main number) + 2 shared titles
        self.assertEqual(len(names), 28)

    def test_every_template_fills_in_for_both_styles(self):
        periods = ["PY", "PM", "PD", "YoY", "YoY Full", "YoY ToDate", "YTD", "MTD", "QTD"]
        for style, language in (("modern", "vi"), ("prefix", "en")):
            config = ProjectConfig({"style": style, "language": language, "cardPeriods": periods, "maxDateMeasure": "Last"})
            for measure in make_plan(new_model(), config)["measures"]:
                self.assertNotRegex(measure["expression"] + measure["formatStringExpression"], r"[{}]")

    def test_project_must_choose_periods_and_language(self):
        for missing in ({"language": "en"}, {"cardPeriods": ["PY"]}):
            with self.assertRaises(ValueError):
                make_plan(new_model(), ProjectConfig(missing))

    def test_color_direction(self):
        dax = {m["name"]: m["expression"] for m in make_plan(new_model())["measures"]}
        good, bad = CONFIG["cardColors"]["good"], CONFIG["cardColors"]["bad"]
        self.assertIn(f'diff > 0, "{good}"', dax["# Color Metric A Diff PY"])
        self.assertIn(f'diff > 0, "{bad}"', dax["# Color Metric B Diff PY"])

    def test_percentage_changes_in_points(self):
        for style in ("modern", "prefix"):
            model = new_model()
            model["measures"][0]["formatString"] = "0.0%"
            config = ProjectConfig({"style": style, "language": "en", "cardPeriods": ["PY"]})
            measures = {(m["layerKey"], "Metric A" in m["name"]): m for m in make_plan(model, config)["measures"]}
            self.assertIn(' pp"""', measures["change", True]["formatStringExpression"])
            self.assertNotIn(" pp", measures["change", False]["formatStringExpression"])
            self.assertEqual(measures["compare", True]["formatString"], "0.0%")
            known = {m["name"] for m in measures.values()} | {"Metric A", "Metric B"}
            for measure in measures.values():
                self.assertLessEqual(set(measure["dependsOnMeasures"]), known)

    def test_compared_value_and_change_stay_numbers(self):
        for language in ("vi", "en"):
            config = ProjectConfig({"language": language, "cardPeriods": ["PY"]})
            for measure in make_plan(new_model(), config)["measures"]:
                if measure["layerKey"] in ("compare", "change"):
                    self.assertNotIn('"', measure["expression"])
                    self.assertEqual(measure["formatString"], "")
                    self.assertIn("RETURN", measure["formatStringExpression"])

    def test_main_number_has_the_units_of_its_rows(self):
        for style in ("modern", "prefix"):
            for language, unit in (("vi", " tỷ"), ("en", "bn")):
                model = new_model()
                model["measures"][0]["formatString"] = "0.0%"
                plan = make_plan(model, ProjectConfig({"style": style, "language": language, "cardPeriods": ["PY", "PM"]}))
                self.assertEqual([c["main"] for c in plan["cards"]], ["Metric A", "# Main Metric B"])  # % has no units
                main = next(m for m in plan["measures"] if m["name"] == "# Main Metric B")
                compare = next(m for m in plan["measures"] if m["layerKey"] == "compare" and "Metric B" in m["name"])
                self.assertEqual(main["expression"], "[Metric B]")
                self.assertIn(unit, main["formatStringExpression"])
                shared = lambda m: m["formatStringExpression"].partition("\n")[2]
                self.assertEqual(shared(main), shared(compare))
                self.assertTrue(all("main" not in names for c in plan["cards"] for names in c["periods"]))

    def test_origin_label(self):
        self.assertEqual(parse_origin("# Metric B=Label B"), ("# Metric B", "Label B"))
        self.assertEqual(parse_origin("# Metric B"), ("# Metric B", "Metric B"))


class CardTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.report = Path(folder.name)
        page = self.report / "definition/pages/p/page.json"
        page.parent.mkdir(parents=True)
        page.write_text(json.dumps({"displayName": "Store", "width": 1000, "height": 700}), encoding="utf-8")

    def add(self, model, page="store", **place):
        return add_card(self.report, page, make_plan(model), ["Label A", "Label B"], place)

    def test_needs_the_measures_and_the_page(self):
        model = new_model()
        with self.assertRaises(ValueError):
            self.add(model)
        model["measures"] += make_plan(model)["measures"]
        with self.assertRaises(ValueError):
            self.add(model, page="Other")

    def test_alt_text_follows_the_report_language(self):
        for language, start in (("vi", "Thẻ chỉ số: Label A"), ("en", "Metric card: Label A"), (None, "Metric card: Label A")):
            model = new_model()
            model["measures"] += make_plan(model)["measures"]
            path = add_card(self.report, "store", make_plan(model), ["Label A", "Label B"], {}, language=language)
            self.assertIn(start, path.read_text(encoding="utf-8"))

    def test_card_uses_every_needed_measure_and_keeps_its_place(self):
        model = new_model()
        model["measures"] += make_plan(model)["measures"]
        self.add(model, x=50)
        path = self.add(model)
        position = json.loads(path.read_text(encoding="utf-8"))["position"]
        self.assertEqual((position["x"], position["tabOrder"]), (50, 0))
        used = set(load_refs(self.report).places)
        self.assertLessEqual({"# Main Metric A", "# Main Metric B", "# Compare Metric A PY", "# Change Metric B YoY ToDate",
                              "# Color Metric B Diff YoY ToDate"}, used)
        self.assertLessEqual(used, {m["name"] for m in model["measures"]})
        self.assertEqual(len(list(self.report.glob("definition/pages/p/visuals/*"))), 1)

    def test_sub_measures_go_right_only_where_they_fit(self):
        model = new_model()
        model["measures"] += make_plan(model)["measures"]

        def card(subs=None, **place):
            with contextlib.redirect_stdout(io.StringIO()):
                path = add_card(self.report, "store", make_plan(model), ["Label A", "Label B"], place, subs)
            data = json.loads(path.read_text(encoding="utf-8"))
            return sub_position(data["visual"]["objects"]), data["position"]["height"], data["visual"]["objects"]

        position, height, below = card()
        self.assertEqual(below["value"][0]["properties"]["labelDisplayUnits"]["expr"]["Literal"]["Value"], "1D")
        self.assertEqual((position, height), ("below", 140))
        self.assertEqual(card("right")[:2], ("below", 140))  # two tiles in 952 px
        card(height=200)
        self.assertEqual(card("right")[:2], ("below", 200))  # its own height stays
        self.assertEqual(card("right", height=60)[:2], ("below", 140))
        position, height, right = card("right", width=1200)
        self.assertEqual((position, height), ("right", 76))
        self.assertEqual(card()[:2], ("right", 76))  # stays as it is
        for name in ("referenceLabel", "referenceLabelTitle", "referenceLabelValue", "referenceLabelDetail"):
            self.assertEqual(right[name], below[name])
        self.assertEqual(card(width=1000)[:2], ("below", 140))  # narrower later on
        self.assertEqual(card("right", width=1200, height=50)[:2], ("below", 140))  # too low for two rows
        card("right", width=1200, height=96)
        self.assertEqual(card("below")[:2], ("below", 140))
        self.assertNotIn("calloutSize", card()[2]["layout"][0]["properties"])

    def test_a_card_with_sub_measures_on_the_right_has_little_empty_space(self):
        page = self.report / "definition/pages/p/page.json"
        page.write_text(json.dumps({"displayName": "Store", "width": 1920, "height": 700}), encoding="utf-8")
        model = new_model()
        model["measures"] += make_plan(model)["measures"]

        def tile(labels, **place):
            path = add_card(self.report, "store", make_plan(model), labels, place, "right")
            data = json.loads(path.read_text(encoding="utf-8"))
            mains = [p["queryRef"] for p in data["visual"]["query"]["queryState"]["Data"]["projections"]]
            path.unlink()
            return tile_of(data["visual"]["objects"], mains, data["position"]["width"], data["position"]["height"], labels)

        row = CONFIG["cardRowWidth"]
        short = tile(["Label A", "Label B"])
        self.assertLess(short.width, 700)  # not half of the page
        self.assertEqual((side_problem(short, row), side_waste(short, row)), ("", ""))
        long = tile(["Label A with a very long name here", "Label B"])
        self.assertGreater(long.width, short.width)
        self.assertGreater(long.share, short.share)
        self.assertEqual(side_problem(long, row), "")
        wide = tile(["Label A", "Label B"], width=1872)
        self.assertLess(wide.share, short.share)  # the main number takes no more than it needs
        self.assertIn("the content only needs", side_waste(wide, row))

    def test_least_empty_space_first(self):
        def way(count, room=1872, *asked):
            return arrange(count, room, 168, 390, *asked)
        self.assertEqual([way(n) for n in (1, 2, 3)], [("right", 1)] * 3)
        self.assertEqual([way(n) for n in (4, 6)], [("right", 2)] * 2)
        self.assertEqual(way(8), ("below", 2))
        self.assertEqual(way(5)[1], 1)  # two lines would not be equal
        self.assertEqual(way(4, 900), ("below", 2))
        self.assertEqual(way(2, 900), ("below", 1))
        self.assertEqual(way(4, 1872, "below"), ("below", 1))
        self.assertEqual(way(4, 1872, None, 1), ("below", 1))
        self.assertEqual(way(4, 900, "right"), ("below", 2))

    def test_four_tiles_stand_in_two_equal_lines(self):
        names = ["Metric A", "Metric B", "Metric C", "Metric D"]
        page = self.report / "definition/pages/p/page.json"
        page.write_text(json.dumps({"displayName": "Store", "width": 1920, "height": 700}), encoding="utf-8")
        model = {"tables": [], "columns": [],
                 "measures": [{"name": n, "tableName": "KPI", "expression": "1"} for n in [*names, "Last"]]}

        def plan():
            found = plan_cards(model, names, CONFIG["cardPeriods"], CONFIG)
            return {**found, "originTables": {m["name"].lower(): m["tableName"] for m in model["measures"]}}
        model["measures"] += plan()["measures"]

        def card(subs=None, lines=None, **place):
            with contextlib.redirect_stdout(io.StringIO()):
                path = add_card(self.report, "store", plan(), names, place, subs, lines=lines)
            data = json.loads(path.read_text(encoding="utf-8"))
            objects, position = data["visual"]["objects"], data["position"]
            mains = [p["queryRef"] for p in data["visual"]["query"]["queryState"]["Data"]["projections"]]
            tile = tile_of(objects, mains, position["width"], position["height"], names)
            return sub_position(objects), grid_of(objects, 4), position, tile, group_problem(objects, mains, 1872, names, 390)

        subs, grid, position, tile, problem = card()
        self.assertEqual((subs, grid, position["height"], tile.height, problem), (RIGHT, (2, 2), 164, 76, ""))
        self.assertLess(position["width"], 1400)  # room for another visual next to it
        self.assertEqual((side_problem(tile, 390), side_waste(tile, 390)), ("", ""))
        self.assertEqual(card()[:3], (subs, grid, position))  # stays as it is
        subs, grid, position, _, problem = card("below", 1)
        self.assertEqual((subs, grid, position["width"], position["height"]), ("below", (4, 1), 1872, 140))
        self.assertIn("2 equal rows", problem)
        self.assertEqual(card()[:2], ("below", (4, 1)))
        self.assertEqual(card("right")[:2], (RIGHT, (2, 2)))
        self.assertEqual(card(width=900)[:2], ("below", (2, 2)))
        self.assertEqual(card(width=900)[2]["height"], 292)

    def test_lines_have_the_same_number_of_tiles(self):
        with self.assertRaises(ValueError):
            add_card(self.report, "store", {"cards": [{}] * 5, "measures": []}, [], {}, lines=2)
        def value(text):
            return {"expr": {"Literal": {"Value": text}}}
        objects = {"layout": [{"properties": {"orientation": value("0D"), "columnCount": value("3L")}}]}
        self.assertIn("uneven", group_problem(objects, list("abcde"), 1872, [], 390))
        self.assertEqual(group_problem(objects, list("abcdef"), 1872, [], 390), "")
        del objects["layout"][0]["properties"]["orientation"]
        self.assertEqual(group_problem(objects, list("abcde"), 1872, [], 390), "")  # one line that scrolls

    def test_generated_cards_follow_the_measure_rules(self):
        for style in ("modern", "prefix"):
            model = {**new_model(), "relationships": []}
            model["measures"][0]["formatString"] = "0.0%"
            config = ProjectConfig({"style": style, "language": "en", "cardPeriods": ["PY", "YoY Full"]})
            plan = make_plan(model, config)
            model["measures"] += [{**m, "action": "skip"} for m in plan["measures"]]
            add_card(self.report, "store", make_plan(model, config), ["Label A", "Label B"], {})
            refs = load_refs(self.report)
            self.assertEqual(len(refs.card_rows), 4)
            # The period is alone on the left; the compared value and its change stand next to each other.
            self.assertFalse(any(row.in_title for row in refs.card_rows))
            self.assertTrue(all("Compare" in row.value and "Change" in row.label for row in refs.card_rows))
            self.assertEqual(check_card_rows(model, refs), [])
            shown = [row.main for row in refs.card_rows]
            self.assertIn("# Main Metric B", shown)
            self.assertEqual({row.main for row in with_real_mains(model, refs.card_rows)}, {"Metric A", "Metric B"})
            # Rows of another metric are still found.
            swapped = [replace(row, main="# Main Metric B") for row in refs.card_rows if row.main == "Metric A"]
            self.assertNotEqual(check_card_rows(model, ReportRefs(card_rows=swapped)), [])


if __name__ == "__main__":
    unittest.main()
