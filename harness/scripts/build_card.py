"""Build a KPI card: all measures behind it, then the card visual itself.

For every main measure and every period, creates
  calculation: compared value, difference, difference %
  display:     main number with the same kind of units as its rows, unless it is a percentage,
               title of the period (left side of a row), compared value and change
               ("1.2bn (+0.2bn | 17.0% ▲)", next to each other on the right side), color of the change
Main number, compared value and change are numbers: units, sign, rate and arrow come from their dynamic format string.
How they are organized: harness/design/MEASURE_RULES.md

1. Preview, then create the measures in the open report (save with Ctrl+S afterwards):
     python harness/scripts/build_card.py --origin "Measure A=Label A" --origin "Measure B=Label B"
     ... --validate-dax            check the DAX, write nothing
     ... --validate-dax --apply    create the measures
2. Add the card to a page of a .pbip report (PBIR format):
     ... --report "source/<Name>.Report" --page "<page>"
     ... --sub-position right      sub-measures next to the main number instead of below it. A card that is too narrow
                                   for whole rows keeps them below (rule L16, setting cardRowWidth).
     ... --lines 2                 tiles in two equal lines. Without these two options a new card takes the
                                   arrangement with the least empty space (rule L18).
   Then the rows are checked against their main measure (check_card_values.py): exit code 1 = conflicts.

Settings in harness.json: cardPeriods and language (required), cardColors, lowerIsBetter, cardRowWidth.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from automate_measures import (  # noqa: E402
    apply_plan_via_mcp,
    generate_measure_plan,
    load_templates,
    validate_plan_dax_via_mcp,
)
from backup import Backup, write_file  # noqa: E402
from card_layout import (  # noqa: E402
    BELOW, CARD_BASE_HEIGHT, COMFORT, GRID, RIGHT, arrange, card_height, fitted, grid_of, group_width, side_problem,
    sub_position, tile_need, tile_of,
)
from check_card_values import check_cards, report_findings  # noqa: E402
from desktop_bridge import apply_changes  # noqa: E402
from extract_model import connect_to_model, extract_full_model  # noqa: E402
from pbi_mcp_client import PowerBIMCPClient  # noqa: E402
from project_config import DEFAULTS, ConfigError, ProjectConfig, load_config  # noqa: E402
from read_pbix import load_model  # noqa: E402
from report_refs import load_refs  # noqa: E402
from tab_order import order_page  # noqa: E402

CARD_LAYERS = ["main", "period", "diff", "diff_pct", "title", "compare", "change", "color"]
VISUAL_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json"
MARGIN = 24
# Without these, themes leave wide margins and a gap above the rows.
CARD_SPACE: Dict[str, Dict[str, Any]] = {
    "padding": {
        "paddingSelection": "Custom", "paddingIndividual": True,
        "topMargin": 10, "bottomMargin": 10, "leftMargin": 14, "rightMargin": 14,
    },
    "spacing": {"verticalSpacing": 0},
    "referenceLabelLayout": {
        "customizePadding": True, "paddingBeforeDivider": 2, "paddingAfterDivider": 4, "labelSpace": 2,
    },
}
# Width of the compared value, in % of the row. Power BI gives the period and the change equal halves of the rest,
# so a wider value cuts off the change.
VALUE_AREA = 15


def plan_cards(
    model: Dict[str, Any], origins: List[str], periods: List[str], config: ProjectConfig, overwrite: bool = False
) -> Dict[str, Any]:
    """One plan for all cards; measures shared by cards, such as titles, appear once."""
    measures: Dict[str, Dict[str, Any]] = {}
    cards = []
    for origin in origins:
        plan = generate_measure_plan(
            model, origin, load_templates(config.templates_path), periods, CARD_LAYERS,
            style=config["style"], label_table=config["labelTable"], date_col=config["dateColumn"],
            yoy_mode=config["yoyMode"], max_date_measure=config["maxDateMeasure"], overwrite=overwrite,
            colors=config["cardColors"], lower_is_better=config.names("lowerIsBetter"),
            language=config["language"],
        )
        for measure in plan["measures"]:
            measures.setdefault(measure["name"].lower(), measure)
        cards.append({
            "origin": plan["originMeasure"],
            # The measure on the card: the origin itself if it needs no units.
            "main": next((m["name"] for m in plan["measures"] if m["layerKey"] == "main"), plan["originMeasure"]),
            "periods": [
                {m["layerKey"]: m["name"] for m in plan["measures"]
                 if m["period"] == period and m["layerKey"] != "main"} for period in periods
            ],
        })
    planned = sorted(measures.values(), key=lambda m: m["creationStep"])
    actions = [m["action"] for m in planned]
    return {
        "originMeasure": ", ".join(card["origin"] for card in cards),
        "style": config["style"],
        "summary": {
            "toCreate": actions.count("create"), "toUpdate": actions.count("update"),
            "toSkipExisting": actions.count("skip"),
        },
        "measures": planned,
        "cards": cards,
    }


def literal(value: Any) -> Dict[str, Any]:
    if isinstance(value, bool):
        text = str(value).lower()
    elif isinstance(value, (int, float)):
        text = f"{value}D"
    else:
        text = "'" + value.replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": text}}}


def literals(values: Dict[str, Any]) -> Dict[str, Any]:
    return {name: literal(value) for name, value in values.items()}

# Read aloud to people who cannot see the card, so in the language of the report.
ALT_TEXTS = {
    "vi": "Thẻ chỉ số: {}, kèm giá trị so sánh và phần trăm thay đổi.",
    "en": "Metric card: {}, with the compared values and the percentage of change.",
}



def card_visual(
    cards: List[Dict[str, Any]], labels: List[str], tables: Dict[str, str], position: Dict[str, float],
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """PBIR visual.json with one tile per main measure and one reference label per period."""

    def field(name: str) -> Dict[str, Any]:
        return {"Measure": {"Expression": {"SourceRef": {"Entity": tables[name.lower()]}}, "Property": name}}

    def bound(name: str) -> Dict[str, Any]:
        return {"expr": field(name)}

    projections = []
    references: Dict[str, List[Dict[str, Any]]] = {
        "referenceLabel": [], "referenceLabelTitle": [],
        # Power BI puts the detail right next to the value. Without the transparency it gets a grey background.
        "referenceLabelDetail": [{
            # Display units would scale the numbers a second time.
            "properties": literals(
                {"show": True, "detailTransparency": 100, "detailDisplayUnits": 1, "showBlankAs": " "}),
            "selector": {"id": "default"},
        }],
        "referenceLabelValue": [{
            "properties": literals({"valueDisplayUnits": 1, "showBlankAs": "–"}), "selector": {"id": "default"},
        }],
    }
    for card, label in zip(cards, labels):
        main = card["main"]
        query_ref = f"{tables[main.lower()]}.{main}"
        projections.append(
            {"field": field(main), "queryRef": query_ref, "nativeQueryRef": main, "displayName": label}
        )
        for order, names in enumerate(card["periods"]):
            fixed = {"metadata": query_ref, "id": "field-" + short_id(query_ref, names["period"])}
            # Values that come from a measure need a selector that covers the data.
            data = {"data": [{"dataViewWildcard": {"matchingOption": 0}}], **fixed}
            references["referenceLabel"].append(
                {"properties": {"value": bound(names["compare"])}, "selector": {**data, "order": order}}
            )
            references["referenceLabelTitle"] += [
                {"properties": {"titleContentType": literal("custom")}, "selector": fixed},
                {"properties": {"titleText": bound(names["title"])}, "selector": data},
            ]
            references["referenceLabelDetail"].append({
                "properties": {
                    "detailValue": bound(names["change"]),
                    "detailFontColor": {"solid": {"color": bound(names["color"])}},
                },
                "selector": data,
            })
    default = {"id": "default"}
    return {
        "$schema": VISUAL_SCHEMA,
        "name": "card" + short_id(*(card["origin"] for card in cards)),
        "position": position,
        "visual": {
            "visualType": "cardVisual",
            "query": {"queryState": {"Data": {"projections": projections}}},
            "objects": {
                "layout": [{"properties": {
                    "style": literal("Cards"),
                    "maxTiles": {"expr": {"Literal": {"Value": f"{len(cards)}L"}}},
                }}],
                # Automatic units ("bn", "M") would differ from the units of the rows.
                "value": [{"properties": literals({"labelDisplayUnits": 1}), "selector": default}],
                "divider": [{"properties": {"show": literal(False)}, "selector": default}],
                "padding": [{"properties": literals(CARD_SPACE["padding"]), "selector": default}],
                "spacing": [{"properties": literals(CARD_SPACE["spacing"]), "selector": default}],
                "referenceLabelLayout": [{
                    "properties": {
                        **literals(CARD_SPACE["referenceLabelLayout"]),
                        "style": literal("tabular"), "arrangement": literal("rows"), "valueArea": literal(VALUE_AREA),
                    },
                    "selector": default,
                }],
                **references,
            },
            "visualContainerObjects": {
                "title": [{"properties": {"show": literal(False)}}],
                "general": [{"properties": {"altText": literal(
                    ALT_TEXTS.get(language or "", ALT_TEXTS["en"]).format(", ".join(labels))
                )}}],
            },
        },
    }


def short_id(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def find_page(report: Path, name: str) -> Path:
    names = []
    for path in sorted((report / "definition" / "pages").glob("*/page.json")):
        page = json.loads(path.read_text(encoding="utf-8-sig"))
        names.append(page["displayName"])
        if page["displayName"].casefold() == name.casefold():
            return path
    if not names:
        raise ValueError(f"{report} is not a .Report folder in PBIR format (definition/pages is missing)")
    raise ValueError(f'there is no page "{name}". Pages: {", ".join(names)}')


def add_card(
    report: Path, page_name: str, plan: Dict[str, Any], labels: List[str], place: Dict[str, float],
    subs: Optional[str] = None, row_width: float = DEFAULTS["cardRowWidth"],
    value_font: Optional[float] = None, lines: Optional[int] = None, backup: Optional[Backup] = None,
    language: Optional[str] = None,
) -> Path:
    """Write the card; running again for the same measures updates it and keeps its place on the page.

    `subs`: sub-measures "below" or "right"; `lines`: 1 or 2 lines of tiles. None = as the card has them now; a new card
    gets what leaves the least empty space. Sub-measures only go right where they fit.
    """
    count = len(plan["cards"])
    if lines and count % lines:
        raise ValueError(f"{count} tiles cannot be split evenly into {lines} rows; add or remove one")
    missing = [m["name"] for m in plan["measures"] if m["action"] == "create"]
    if missing:
        raise ValueError("the model does not have these measures yet; run with --apply and save first: " + ", ".join(missing))
    page_file = find_page(report, page_name)
    page = json.loads(page_file.read_text(encoding="utf-8-sig"))
    tables = {m["name"].lower(): m["tableName"] for m in plan["measures"]} | plan["originTables"]
    visual = card_visual(plan["cards"], labels, tables, {}, language)
    path = page_file.parent / "visuals" / visual["name"] / "visual.json"
    rows = max(len(card["periods"]) for card in plan["cards"])
    before = before_lines = None
    if path.is_file():
        current = json.loads(path.read_text(encoding="utf-8-sig"))
        position = current["position"]
        before = sub_position(current["visual"].get("objects", {})) or BELOW
        before_lines = grid_of(current["visual"].get("objects", {}), count)[1]
    else:
        used = [json.loads(p.read_text(encoding="utf-8-sig"))["position"].get("z", 0)
                for p in page_file.parent.glob("visuals/*/visual.json")]
        position = {
            "x": MARGIN, "y": MARGIN, "z": max(used, default=0) + 1,
            "width": page["width"] - MARGIN - place.get("x", MARGIN), "height": CARD_BASE_HEIGHT,
        }
    position = {**position, **place}
    height = position["height"]
    objects = visual["visual"]["objects"]
    if value_font:
        objects["value"][0]["properties"]["fontSize"] = literal(value_font)
    mains = [p["queryRef"] for p in visual["visual"]["query"]["queryState"]["Data"]["projections"]]
    callout = tile_of(objects, mains, 0, 0, labels).callout
    wanted = subs or before
    if before_lines and lines not in (None, before_lines) and "width" not in place:
        position["width"] = page["width"] - MARGIN - position["x"]
    if before is None or subs or lines:
        # A card that exists keeps what the user did not ask to change.
        subs, lines = arrange(count, position["width"], callout, row_width, wanted,
                              lines or (before_lines if subs != RIGHT else None))
        subs = wanted or subs  # what does not fit is reported below, with the reason
    else:
        subs, lines = before, before_lines
    if (subs, lines) != (before, before_lines) and "height" not in place:
        position["height"] = card_height(subs, rows, lines)
    if lines != before_lines and (subs == RIGHT or lines > 1) and "width" not in place:
        # As wide as its content: what is left of the page is for another visual.
        need = tile_need(subs, callout, row_width) * COMFORT
        position["width"] = min(position["width"], round(group_width(count, lines, need)))
    if lines > 1:
        objects["layout"][0]["properties"] = {
            "style": literal("Cards"), "orientation": literal(GRID),
            "columnCount": {"expr": {"Literal": {"Value": f"{count // lines}L"}}},
            "rowCount": {"expr": {"Literal": {"Value": f"{lines}L"}}},
        }
    if subs == RIGHT:
        tile = fitted(tile_of(objects, mains, position["width"], position["height"], labels))
        problem = side_problem(tile, row_width)
        if problem:
            subs = BELOW
            position["height"] = max(height, card_height(BELOW, rows, lines))
            print(f"Sub-metrics stay below so that no text is cut off: {problem}. The card is {position['height']:g} px high.")
        else:
            objects["layout"][0]["properties"]["calloutSize"] = literal(tile.share)
            objects["referenceLabelLayout"][0]["properties"]["verticalAlignment"] = literal("middle")
    objects["referenceLabelLayout"][0]["properties"]["position"] = literal(subs)
    visual["position"] = position
    write_file(path, json.dumps(visual, indent=2, ensure_ascii=False) + "\n", backup)
    order_page(page_file.parent, backup)
    return path


def print_plan(plan: Dict[str, Any]) -> None:
    action = {m["name"]: m["action"] for m in plan["measures"]}
    marks = {"create": "create", "update": "update", "skip": "exists"}
    for card in plan["cards"]:
        print(f"\n[{card['origin']}]")
        if card["main"] in action:
            print(f"  {marks[action[card['main']]]:<9} {'main':<9} {card['main']}")
        for names in card["periods"]:
            for layer, name in names.items():
                print(f"  {marks[action[name]]:<9} {layer:<9} {name}")
    print()


def parse_origin(text: str) -> Tuple[str, str]:
    """'measure=label' -> both; without a label, use the measure name without '#'."""
    name, _, label = text.partition("=")
    return name.strip(), label.strip() or name.strip().lstrip("# ")


def run_in_desktop(plan: Dict[str, Any], instance: str, validate: bool, apply: bool) -> None:
    with PowerBIMCPClient(readonly=not apply) as client:
        connect_to_model(client, target_name=instance, wait_seconds=15)
        if validate:
            result = validate_plan_dax_via_mcp(client, plan)
            print(json.dumps(result.get("validationResult", result), indent=2, ensure_ascii=False))
        if apply:
            print(json.dumps(apply_plan_via_mcp(client, plan), indent=2, ensure_ascii=False))
            print("Done. Press Ctrl+S in Power BI Desktop to save.")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        config = load_config()
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--origin", action="append", required=True, type=parse_origin, metavar="MEASURE=LABEL",
                        help="Main measure and its label on the card. Repeat for more tiles.")
    parser.add_argument("--periods", default=",".join(config["cardPeriods"]))
    parser.add_argument("--instance", default=config["reportName"], help="Power BI Desktop window name.")
    parser.add_argument("--model", type=Path, help="Preview from a .pbix or semantic_model.json instead.")
    parser.add_argument("--overwrite", action="store_true", help="Update measures that already exist.")
    parser.add_argument("--validate-dax", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create the measures in Power BI Desktop.")
    parser.add_argument("--report", type=Path, help="PBIR .Report folder to add the card to.")
    parser.add_argument("--page", help="Display name of the page.")
    parser.add_argument("--sub-position", choices=(BELOW, RIGHT),
                        help="Sub-measures below the main number or to its right, if they fit there.")
    parser.add_argument("--lines", type=int, choices=(1, 2),
                        help="Lines of tiles, all with the same number of tiles (default: least empty space).")
    for name in ("x", "y", "width", "height"):
        parser.add_argument(f"--{name}", type=float)
    args = parser.parse_args()
    if bool(args.report) != bool(args.page):
        parser.error("--report and --page go together.")
    if args.report and args.apply:
        parser.error("Run --apply first and save with Ctrl+S, then run again with --report.")
    if args.model and (args.apply or args.validate_dax):
        parser.error("--model is for previews; --apply and --validate-dax need Power BI Desktop.")

    try:
        model = load_model(args.model) if args.model else extract_full_model(
            target_name=args.instance, output_json=config.output_dir / "semantic_model.json", wait_seconds=15)
        origins = [name for name, _ in args.origin]
        periods = [p.strip() for p in args.periods.split(",") if p.strip()]
        plan = plan_cards(model, origins, periods, config, args.overwrite)
        plan["originTables"] = {m["name"].lower(): m["tableName"] for m in model["measures"]}
        print_plan(plan)
        if args.report:
            place = {k: getattr(args, k) for k in ("x", "y", "width", "height") if getattr(args, k) is not None}
            backup = Backup("build_card", config, [args.report])
            path = add_card(args.report, args.page, plan, [label for _, label in args.origin], place,
                            args.sub_position, config["cardRowWidth"], config["fontSizes"].get("cardValue"), args.lines, backup,
                            config["language"])
            print(f"Card written to {path}\n{backup.message()}")
            if config["autoReload"]:
                print(apply_changes(args.report)[1])
            if args.model:
                print("Meaning not checked: the report has to be open. Run check_card_values.py once it is.")
                return 0
            return report_findings(*check_cards(model, load_refs(args.report), config, args.instance, args.page))
        if args.validate_dax or args.apply:
            run_in_desktop(plan, args.instance, args.validate_dax, args.apply)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Could not create the card: {error}", file=sys.stderr)
        return 1
    if not args.apply:
        print("Preview only, nothing written. Add --apply to create the measures.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
