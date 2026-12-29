"""Measure how long the query of every visual takes in the open Power BI Desktop, slowest first (read-only).

Usage: python harness/scripts/time_visuals.py <Name.Report> [--page <page>] [--runs 3] [--instance <window>] [--detail] [--dax]

Each visual gets one query with its fields and all measures it shows, also those in titles, rows and colors.
The cache is cleared before every run and the fastest run counts. The time of an empty query is taken off.
Not included: the filters of the report, and the time Power BI needs to draw. Use it to compare visuals, not as the
time a reader waits. --detail runs every query once more and says how much of its time goes into calculating formulas and
how much into reading data: simplify the measures, or read fewer rows and columns. --dax prints the queries instead of running them; it needs no Power BI Desktop.
Exit code: 0 = measured, 1 = some queries failed, 2 = could not measure.
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_card_values import query_rows  # noqa: E402
from check_links import used_and_left  # noqa: E402
from extract_model import connect_to_model  # noqa: E402
from pbi_mcp_client import PowerBIMCPClient  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from report_parts import ReportParts, VisualPart, field_refs, load_parts, source_table  # noqa: E402
from tmdl import level_columns, model_folder, read_folder  # noqa: E402

# Power BI asks for about this many rows at first.
MAX_ROWS = 501
EMPTY_RUNS = 5
AGGREGATIONS = {0: "SUM", 1: "AVERAGE", 2: "DISTINCTCOUNT", 3: "MIN", 4: "MAX", 5: "COUNTA", 6: "MEDIAN", 7: "STDEV.P", 8: "VAR.P"}
Levels = Dict[Tuple[str, str, str], str]  # (table, hierarchy, level), lower case -> column


@dataclass
class Query:
    visual: VisualPart
    dax: str = ""
    skipped: List[str] = field(default_factory=list)  # fields that are not in the query
    ms: Optional[float] = None
    error: str = ""
    detail: str = ""  # formulas and reading data


def column_dax(table: str, name: str) -> str:
    return "'" + table.replace("'", "''") + "'[" + name.replace("]", "]]") + "]"


def measure_dax(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def query_of(visual: VisualPart, own: set, levels: Levels) -> Query:
    """The query of a visual; `dax` is empty if it shows no data."""
    groups: Dict[str, None] = {}
    values: Dict[str, None] = {}
    result = Query(visual)

    def add(node: Any) -> bool:
        if not isinstance(node, dict):
            return False
        if "Column" in node:
            table, _ = source_table(node["Column"]["Expression"], {})
            if table:
                groups[column_dax(table, node["Column"]["Property"])] = None
            return bool(table)
        if "Aggregation" in node:
            inner = node["Aggregation"]["Expression"].get("Column")
            function = AGGREGATIONS.get(node["Aggregation"].get("Function"))
            table = source_table(inner["Expression"], {})[0] if inner else None
            if table and function:
                values[f"{function}({column_dax(table, inner['Property'])})"] = None
            return bool(table and function)
        if "HierarchyLevel" in node:
            level = node["HierarchyLevel"]
            hierarchy = level.get("Expression", {}).get("Hierarchy", {})
            table, _ = source_table(hierarchy.get("Expression"), {})
            column = levels.get((str(table).casefold(), str(hierarchy.get("Hierarchy")).casefold(), str(level.get("Level")).casefold()))
            if table and column:
                groups[column_dax(table, column)] = None
            return bool(table and column)
        return "Measure" in node  # below, with the measures of the formatting

    for name, node in visual.fields.items():
        if not add(node):
            result.skipped.append(name)
    for ref in field_refs(used_and_left(visual)[0]):
        if ref.kind == "Measure":
            if ref.in_report or (ref.table.lower(), ref.name.lower()) in own:
                result.skipped.append(ref.name)
            else:
                values[measure_dax(ref.name)] = None
    if visual.fields and (groups or values):
        columns = [*groups, *(f'"v{i}", {dax}' for i, dax in enumerate(values))]
        body = f"SUMMARIZECOLUMNS({', '.join(columns)})" if groups else f"ROW({', '.join(columns)})"
        result.dax = f"EVALUATE TOPN({MAX_ROWS}, {body})" if groups else f"EVALUATE {body}"
    result.skipped = list(dict.fromkeys(result.skipped))
    return result


def queries_of(parts: ReportParts, levels: Levels, page: Optional[str] = None) -> List[Query]:
    visuals = [v for v in parts.visuals if not v.hidden and (not page or parts.pages[v.page].casefold() == page.casefold())]
    if page and page.casefold() not in {name.casefold() for name in parts.pages.values()}:
        raise ValueError(f'there is no page "{page}". Pages: {", ".join(parts.pages.values())}')
    return [q for q in (query_of(v, parts.own_measures, levels) for v in visuals) if q.dax or q.skipped]


def fastest(run: Callable[[], Any], before: Callable[[], Any], runs: int) -> float:
    """Milliseconds."""
    times = []
    for _ in range(runs):
        before()
        start = time.perf_counter()
        run()
        times.append((time.perf_counter() - start) * 1000)
    return min(times)


def measure(client: PowerBIMCPClient, queries: List[Query], runs: int) -> bool:
    """Fill in the times. Returns whether the cache could be cleared."""
    cold = True

    def clear() -> None:
        nonlocal cold
        if cold:
            try:
                client.call_tool("dax_query_operations", {"request": {"operation": "ClearCache"}})
            except RuntimeError:
                cold = False

    # The first queries of a connection are slow; counted as an empty query, they would hide the time of every visual.
    empty = fastest(lambda: query_rows(client, 'EVALUATE ROW("v", 1)'), lambda: None, max(runs, EMPTY_RUNS))
    for query in queries:
        if query.dax:
            try:
                query.ms = max(0.0, fastest(lambda: query_rows(client, query.dax), clear, runs) - empty)
            except TimeoutError:
                raise  # the server is still busy, so later times would be wrong
            except RuntimeError as error:
                query.error = str(error).splitlines()[0][:200]
    return cold


def detail_of(answer: Any) -> str:
    """Where the time of a query goes, from the metrics of the server; "" if it gives none."""
    metrics = answer.get("executionMetrics") if isinstance(answer, dict) else None
    metrics = (metrics or {}).get("calculatedExecutionMetrics") or {}
    if "formulaEngineDuration" not in metrics or "storageEngineDuration" not in metrics:
        return ""
    # In DirectQuery mode the data is read by the source instead.
    reading = metrics["storageEngineDuration"] + metrics.get("totalDirectQueryDuration", 0)
    reads = metrics.get("storageEngineQueryCount", 0) + metrics.get("totalDirectQueryCount", 0)
    return f"formulas {metrics['formulaEngineDuration']:.0f} ms, reading data {reading:.0f} ms in {reads} reads"


def add_details(client: PowerBIMCPClient, queries: List[Query], cold: bool) -> None:
    for query in queries:
        if query.ms is None:
            continue
        try:
            if cold:
                client.call_tool("dax_query_operations", {"request": {"operation": "ClearCache"}})
            query.detail = detail_of(client.call_tool("dax_query_operations", {"request": {
                "operation": "Execute", "query": query.dax, "getExecutionMetrics": True, "executionMetricsOnly": True}}))
        except TimeoutError:
            raise
        except RuntimeError:
            continue  # the time itself is known


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--page", help="Only this page.")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--instance", help="Power BI Desktop window name (default: reportName).")
    parser.add_argument("--detail", action="store_true", help="Split the time into formulas and reading data.")
    parser.add_argument("--dax", action="store_true", help="Print the queries, run nothing.")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    try:
        config = load_config()
        parts = load_parts(args.report)
        model = model_folder(args.report) if args.report.is_dir() else None
        queries = queries_of(parts, level_columns(read_folder(model)) if model else {}, args.page)
        if args.dax:
            for query in queries:
                print(f"-- {parts.place(query.visual)}\n{query.dax or '-- could not be measured: ' + ', '.join(query.skipped)}\n")
            return 0
        with PowerBIMCPClient(readonly=True, timeout=240) as client:
            connect_to_model(client, target_name=args.instance or config["reportName"], wait_seconds=15)
            cold = measure(client, queries, args.runs)
            if args.detail:
                add_details(client, queries, cold)
    except (OSError, ConfigError, ValueError, KeyError, RuntimeError) as error:
        print(f"Could not measure: {error}", file=sys.stderr)
        return 2
    for query in sorted((q for q in queries if q.ms is not None), key=lambda q: -(q.ms or 0)):
        note = f"  (without {', '.join(query.skipped)})" if query.skipped else ""
        print(f"{query.ms:8.0f} ms  {parts.place(query.visual)}{note}")
        if args.detail:
            print(f"               {query.detail or 'no details from the server'}")
    failed = [q for q in queries if q.error]
    for query in failed:
        print(f"     ERROR     {parts.place(query.visual)}: {query.error}")
    for query in queries:
        if not query.dax:
            print(f"  skipped    {parts.place(query.visual)}: {', '.join(query.skipped)}")
    print("\nQuery times, without the filters of the report and the time to draw."
          + ("" if cold else " The cache could not be cleared, so real times may be higher."))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
