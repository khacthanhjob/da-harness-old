import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from check_contrast import Palette, check_report, contrast, rgb, tint  # noqa: E402
from report_parts import ReportParts, VisualPart  # noqa: E402

THEME = {"background": "#FFFFFF", "foreground": "#222222", "dataColors": ["#000000", "#808080"]}


def literal(value):
    return {"expr": {"Literal": {"Value": value}}}


def color(code):
    return {"solid": {"color": literal(f"'{code}'")}}


def themed(number, percent=0):
    return {"solid": {"color": {"expr": {"ThemeDataColor": {"ColorId": number, "Percent": percent}}}}}


def by_measure(name):
    return {"solid": {"color": {"expr": {"Measure": {"Expression": {"SourceRef": {"Entity": "T"}}, "Property": name}}}}}


def block(selector=None, **props):
    return {"properties": props, **({"selector": selector} if selector else {})}


def title(**props):
    return {"title": [block(text=literal("'Title A'"), **props)]}


def check(*visuals, page_objects=None, formulas=None):
    parts = ReportParts(pages={"p1": "Page A"}, visuals=list(visuals), page_objects={"p1": page_objects or {}})
    return check_report(parts, Palette([THEME], formulas or {}))


class ContrastTest(unittest.TestCase):
    def test_ratio(self):
        self.assertAlmostEqual(contrast(rgb("#000000"), rgb("#FFFFFF")), 21)
        self.assertAlmostEqual(contrast(rgb("#777777"), rgb("#FFFFFF")), 4.48, 2)
        self.assertEqual(tint((0, 100, 200), -0.5), (0, 50, 100))
        self.assertEqual(tint((0, 0, 0), 0.2), (51, 51, 51))

    def only(self, *visuals, **extra):
        pairs = check(*visuals, **extra)
        self.assertEqual(len(pairs), 1, pairs)
        return pairs[0]

    def visual(self, kind="shape", **extra):
        return VisualPart("v1", "p1", kind, box=(10, 10, 50, 50), z=5, **extra)

    def test_title_on_its_background(self):
        found = self.only(self.visual(containers={**title(fontColor=color("#FFFFFF")), "background": [block(color=color("#000000"))]}))
        self.assertAlmostEqual(found.ratio, 21)

    def test_theme_color_with_tint(self):
        found = self.only(self.visual(containers=title(fontColor=themed(2, 0.6))))
        self.assertIn("#999999", found.detail)
        self.assertLess(found.ratio, found.needed)

    def test_large_text_needs_less(self):
        def needed(**props):
            return self.only(self.visual(containers=title(**props))).needed
        self.assertEqual(needed(fontSize=literal("12D")), 4.5)
        self.assertEqual(needed(fontSize=literal("18D")), 3)
        self.assertEqual(needed(fontSize=literal("14D")), 4.5)
        self.assertEqual(needed(fontSize=literal("14D"), bold=literal("true")), 3)

    def test_worst_color_of_a_measure_counts(self):
        visual = self.visual(containers=title(fontColor=by_measure("Color A")))
        found = self.only(visual, formulas={"color a": 'IF([Measure A] > 0, "#000000", "#EEEEEE")'})
        self.assertIn("#EEEEEE", found.detail)
        self.assertIsNone(self.only(visual).ratio)

    def test_see_through_visual_shows_the_page_or_a_shape(self):
        visual = self.visual(containers={**title(), "background": [block(show=literal("false"))]})
        dark = {"background": [block(color=color("#222222"), transparency=literal("0D"))]}
        self.assertAlmostEqual(self.only(visual, page_objects=dark).ratio, 1)
        shape = VisualPart("s1", "p1", "shape", box=(0, 0, 100, 100), objects={"fill": [block(fillColor=color("#FFFFFF"))]},
                           containers={"title": [block(show=literal("false"))]})
        self.assertGreater(self.only(visual, shape, page_objects=dark).ratio, 10)

    def test_text_on_a_picture_is_not_judged(self):
        visual = self.visual(containers={**title(), "background": [block(show=literal("false"))]})
        picture = {"background": [block(image={"image": {"url": {"expr": {"ResourcePackageItem": {"ItemName": "a.png"}}}}})]}
        self.assertIsNone(self.only(visual, page_objects=picture).ratio)

    def test_selected_button_without_its_own_text_color_is_not_judged(self):
        objects = {"value": [block({"id": "default"}, fontColor=color("#000000"))],
                   "fillCustom": [block({"id": "default"}, fillColor=color("#FFFFFF")),
                                  block({"id": "selected"}, fillColor=color("#000000"))]}
        hidden = {"title": [block(show=literal("false"))]}
        pairs = check(self.visual("advancedSlicerVisual", objects=objects, containers=hidden))
        self.assertEqual([p.ratio is None for p in pairs], [False, True])

    def test_text_box(self):
        runs = [{"value": "Text A", "textStyle": {"color": "#FFFFFF", "fontSize": "12pt"}}, {"value": " "}]
        box = self.visual("textbox", objects={"general": [block(paragraphs=[{"textRuns": runs}])]})
        self.assertAlmostEqual(self.only(box).ratio, 1)


if __name__ == "__main__":
    unittest.main()
