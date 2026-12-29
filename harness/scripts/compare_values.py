"""Compare the numbers of a report before and after a change to its measures, in the open Power BI Desktop (read-only).

Usage: python harness/scripts/compare_values.py save <Name.Report> [--instance <window>]
       python harness/scripts/compare_values.py check <Name.Report> [--expect "[Measure A]" ...] [--all]
       python harness/scripts/compare_values.py export <Name.Report> [--to <folder>]
       python harness/scripts/compare_values.py known <Name.Report> --file <known.csv>
save:  before the change: keeps the total of every measure, and the numbers of every visual.
check: after the change has been applied: which numbers are different. --expect names measures that are meant to change;
       measures that use them may change too.
export: the numbers of every visual as CSV, to look at or to compare with another source.
known: compare with numbers the user trusts. CSV with the columns measure, filter, value; filter is empty or DAX, such as
       'Table A'[Column A] = "x"; several filters are separated by ;; .
The filters of the report are not applied. New data also changes numbers: do not refresh between the two.
Exit code: 0 = only expected differences, 1 = others, 2 = could not compare.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_measure_graph import parse_dax_references  # noqa: E402
from check_card_values import query_rows  # noqa: E402
from extract_model import connect_to_model  # noqa: E402
from pbi_mcp_client import PowerBIMCPClient  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from report_parts import load_parts  # noqa: E402
from time_visuals import MAX_ROWS, measure_dax, queries_of  # noqa: E402
from tmdl import iter_dax, level_columns, model_folder, names_in, read_folder  # noqa: E402

BATCH = 25
LIMIT = 5000  # rows of one visual
Query = Callable[[str], List[Dict[str, Any]]]


def totals(names: List[str], query: Query) -> Dict[str, Any]:
    """Measure -> its total, or {"error": ...}."""
    found: Dict[str, Any] = {}
    for start in range(0, len(names), BATCH):
        batch = names[start:start + BATCH]
        try:
            row = query("EVALUATE ROW(" + ", ".join(f'"v{i}", {measure_dax(n)}' for i, n in enumerate(batch)) + ")")[0]
            # Blank results may be left out of a row.
            values = {str(k).strip("[]"): v for k, v in row.items()}
            found.update({name: values.get(f"v{i}") for i, name in enumerate(batch)})
        except TimeoutError:
            raise
        except (RuntimeError, IndexError) as error:
            if len(batch) == 1:
                found[batch[0]] = {"error": (str(error).splitlines() or [""])[0][:200]}
            else:  # one measure with an error spoils the whole row
                for name in batch:
                    found.update(totals([name], query))
    return found


def visual_rows(report: Path, model: Path, query: Query) -> Dict[str, Any]:
    """Query -> {"place", "rows"}; the query itself is the key, so a visual with other fields is not compared."""
    parts, found = load_parts(report), {}
    for item in queries_of(parts, level_columns(read_folder(model))):
        if not item.dax:
            continue
        dax = item.dax.replace(f"TOPN({MAX_ROWS},", f"TOPN({LIMIT + 1},", 1)
        try:
            rows = query(dax)
        except TimeoutError:
            raise
        except RuntimeError as error:
            found[dax] = {"place": parts.place(item.visual), "error": str(error).splitlines()[0][:200]}
            continue
        if len(rows) <= LIMIT:  # more: which rows come back is not certain
            found[dax] = {"place": parts.place(item.visual), "rows": rows}
    return found


def equal(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def by_group(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Rows by the values of their grouping columns; calculated values are named v0, v1..."""
    def is_value(name: str) -> bool:
        name = name.strip("[]")
        return name[:1] == "v" and name[1:].isdigit()

    return {json.dumps({k: v for k, v in row.items() if not is_value(k)}, ensure_ascii=False, sort_keys=True, default=str):
            {k.strip("[]"): v for k, v in row.items() if is_value(k)} for row in rows}


def differing(old: List[Dict[str, Any]], new: List[Dict[str, Any]]) -> Set[str]:
    """Names of the values that differ; "rows" when a group is there only once."""
    before, after = by_group(old), by_group(new)
    found = {"rows"} if set(before) != set(after) else set()
    for key in set(before) & set(after):
        found |= {n for n in {*before[key], *after[key]} if not equal(before[key].get(n), after[key].get(n))}
    return found


def values_in(dax: str, measures: List[str]) -> Dict[str, str]:
    """v0 -> the measure it shows."""
    found = {}
    for index in range(dax.count('"v')):
        rest = dax.partition(f'"v{index}", ')[2]
        name = next((m for m in measures if rest.startswith(measure_dax(m))), None)
        if name:
            found[f"v{index}"] = name
    return found


def users_of(expected: Set[str], model: Path) -> Set[str]:
    """The measures themselves and all that use them, lower case."""
    texts = read_folder(model)
    names = {m.casefold(): m for t in names_in(texts).values() for m in t.measures.values()}
    uses: Dict[str, Set[str]] = {}
    for _, formula, text in iter_dax(texts):
        kind, _, owner = formula.owner.partition(" ")
        if kind == "measure":
            uses.setdefault(owner.casefold(), set()).update(
                m.casefold() for m in parse_dax_references(text, names, {}, {})["measure_refs"])
    unknown = expected - set(names)
    if unknown:
        raise ValueError(f"the model has no measure {', '.join(sorted(unknown))}")
    found = set(expected)
    while True:
        more = {m for m, used in uses.items() if used & found} - found
        if not more:
            return found
        found |= more


def report_differences(old: Dict[str, Any], new: Dict[str, Any], expected: Set[str], show_all: bool = False) -> int:
    """Print them. Returns the number of unexpected ones."""
    lines, unexpected = [], 0
    names = [*new["measures"], *(n for n in old["measures"] if n not in new["measures"])]
    for name in names:
        a, b = old["measures"].get(name), new["measures"].get(name)
        if name not in old["measures"]:
            lines.append(f"  new       [{name}]")
        elif name not in new["measures"]:
            unexpected += name.casefold() not in expected
            lines.append(f"  gone      [{name}]")
        elif not equal(a, b):
            known = name.casefold() in expected
            unexpected += not known
            lines.append(f"  {'expected ' if known else 'DIFFERENT'} [{name}]: {a} -> {b}")
    compared = skipped = 0
    for dax, item in new["visuals"].items():
        before = old["visuals"].get(dax)
        if not before or "rows" not in before or "rows" not in item:
            skipped += 1
            if "error" in item and before and "rows" in before:
                unexpected += 1
                lines.append(f"  DIFFERENT {item['place']}: now fails with {item['error']}")
            continue
        compared += 1
        found = differing(before["rows"], item["rows"])
        shown = values_in(dax, names)
        measures = sorted({shown.get(v, "an aggregated column") for v in found if v != "rows"})
        if found:
            known = "rows" not in found and all(m.casefold() in expected for m in measures) or \
                bool(expected & {m.casefold() for m in shown.values()}) and all(m.casefold() in expected for m in measures)
            unexpected += not known
            what = ", ".join(measures + (["the groups shown"] if "rows" in found else []))
            lines.append(f"  {'expected ' if known else 'DIFFERENT'} {item['place']}: {what}")
    for line in lines if show_all else lines[:60]:
        print(line)
    if not show_all and len(lines) > 60:
        print(f"  ... and {len(lines) - 60} more (add --all)")
    print(f"Compared {len(new['measures'])} measures and {compared} visuals" + (f", {skipped} visuals could not be compared because their fields changed or they failed" if skipped else "")
          + f". Unexpected differences: {unexpected}.")
    return unexpected


def export(visuals: Dict[str, Any], measures: List[str], folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for dax, item in visuals.items():
        if not item.get("rows"):
            continue
        count += 1
        shown = values_in(dax, measures)
        heads = list(dict.fromkeys(k for row in item["rows"] for k in row))
        name = re.sub(r'[<>:"/\\|?*\s]+', " ", item["place"]).strip()
        with open(folder / f"{count:03d} {name[:80]}.csv", "w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([shown.get(h.strip("[]"), h) for h in heads])
            writer.writerows([[row.get(h) for h in heads] for row in item["rows"]])
    return count


def read_known(file: Path) -> List[Dict[str, str]]:
    with open(file, encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    if not rows or not {"measure", "value"} <= set(rows[0]):
        raise ValueError(f"{file} needs the columns measure, filter, value")
    return rows


def check_known(rows: List[Dict[str, str]], query: Query) -> int:
    """Print those that differ by more than the last digit given. Returns how many."""
    wrong = 0
    for row in rows:
        name, given = row["measure"].strip().strip("[]"), row["value"].strip()
        filters = [f.strip() for f in (row.get("filter") or "").split(";;") if f.strip()]
        try:
            expected = float(given)
        except ValueError:
            raise ValueError(f"[{name}]: {given} is not a number; write it as 1234.5") from None
        digits = len(given.partition(".")[2])
        try:
            found = query(f'EVALUATE ROW("v", CALCULATE({", ".join([measure_dax(name), *filters])}))')
            value = next(iter(found[0].values()), None) if found else None
        except TimeoutError:
            raise
        except RuntimeError as error:
            value = f"error {str(error).splitlines()[0][:200]}"
        if isinstance(value, (int, float)) and abs(value - expected) <= 0.5000001 * 10 ** -digits:
            continue
        wrong += 1
        print(f"  DIFFERENT [{name}] {'; '.join(filters)}: expected {given}, the report gives {value}")
    print(f"Compared {len(rows)} numbers, {wrong} different.")
    return wrong


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["save", "check", "export", "known"])
    parser.add_argument("report", type=Path)
    parser.add_argument("--expect", nargs="+", default=[], metavar="MEASURE")
    parser.add_argument("--to", type=Path, help="Folder for export (default: values in the output folder).")
    parser.add_argument("--file", type=Path, help="CSV for known.")
    parser.add_argument("--instance", help="Power BI Desktop window name (default: reportName).")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    try:
        config = load_config()
        model: Optional[Path] = model_folder(args.report)
        if not model:
            raise ValueError("the .SemanticModel folder of the report was not found")
        store = config.output_dir / "values"
        file = store / f"{args.report.stem}.json"
        if args.command == "check" and not file.is_file():
            raise ValueError("there are no numbers to compare with; run the save command before the change")
        if args.command == "known" and not args.file:
            raise ValueError("the known command needs --file <file.csv>")
        known = read_known(args.file) if args.command == "known" else []
        expected = users_of({m.strip().strip("[]").casefold() for m in args.expect}, model) if args.expect else set()
        measures = sorted(m for t in names_in(read_folder(model)).values() for m in t.measures.values())
        with PowerBIMCPClient(readonly=True, timeout=240) as client:
            connect_to_model(client, target_name=args.instance or config["reportName"], wait_seconds=15)

            def query(dax: str) -> List[Dict[str, Any]]:
                return query_rows(client, dax)

            store.mkdir(parents=True, exist_ok=True)
            (store / ".gitignore").write_text("*\n", encoding="utf-8")  # real numbers do not belong in git
            if known:
                return 1 if check_known(known, query) else 0
            if args.command == "export":
                folder = args.to or store
                print(f"Numbers of {export(visual_rows(args.report, model, query), measures, folder)} visuals written to {folder}")
                return 0
            now = {"measures": totals(measures, query), "visuals": visual_rows(args.report, model, query)}
        now = json.loads(json.dumps(now, default=str))
        if args.command == "save":
            file.write_text(json.dumps(now, ensure_ascii=False), encoding="utf-8")
            for name, value in now["measures"].items():
                if isinstance(value, dict):
                    print(f"  WARN [{name}] fails with: {value['error']}")
            print(f"Numbers of {len(measures)} measures and {len(now['visuals'])} visuals saved to {file}")
            return 0
        return 1 if report_differences(json.loads(file.read_text(encoding="utf-8")), now, expected, args.all) else 0
    except (OSError, ConfigError, ValueError, KeyError, RuntimeError) as error:
        print(f"Could not compare: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
