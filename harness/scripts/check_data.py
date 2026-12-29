"""Look for data that makes numbers wrong without any error message, in the open Power BI Desktop (read-only).

Usage: python harness/scripts/check_data.py <Name.Report> [--deep] [--instance <window>] [--dax]
  D1  values of a relationship that the other table does not have: their rows end up under (Blank)
  D2  rows without a value in the column of a relationship
  D3  days that are missing in a date table: time comparisons skip them
  D4  tables without rows
  D5  (--deep, slow on large tables) rows that are in a table more than once
These are reminders: whether something is wrong with the data is for its owner to say.
--dax prints the queries instead of running them. Exit code: 0 = nothing found, 1 = found, 2 = could not check.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_card_values import query_rows  # noqa: E402
from extract_model import connect_to_model  # noqa: E402
from pbi_mcp_client import PowerBIMCPClient  # noqa: E402
from project_config import ConfigError, load_config  # noqa: E402
from time_visuals import column_dax  # noqa: E402
from tmdl import NAME, model_folder, read_folder, scan, unquote  # noqa: E402

AUTOMATIC = re.compile(r"(?:LocalDateTable|DateTableTemplate)_", re.IGNORECASE)
SAMPLES = 5
Column = Tuple[str, str]


class Relation(NamedTuple):
    many: Column
    one: Column


class Check(NamedTuple):
    code: str
    place: str
    dax: str  # one row: the count, and for some checks an example
    message: str


def table_dax(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


def read_model(texts: Dict[Path, str]) -> Tuple[List[Relation], List[str], Dict[Column, str]]:
    """Relationships, tables, and the data type of every column (lower case)."""
    relations, tables, types = [], [], {}
    for text in texts.values():
        ends: Dict[str, Column] = {}
        column = ""
        for line in scan(text)[0]:
            value = text[line.start:line.end].strip()
            if line.name:
                column = line.name if line.kind == "column" else ""
                if line.kind == "table" and not line.is_ref and not AUTOMATIC.match(line.name):
                    tables.append(line.name)
                if line.kind == "relationship":
                    ends = {}
            elif line.kind == "dataType" and column:
                types[line.table.casefold(), column.casefold()] = value.casefold()
            elif line.kind in ("fromColumn", "toColumn"):
                match = re.fullmatch(rf"(?P<table>{NAME})\.(?P<column>.+)", value)
                if match:
                    ends[line.kind] = unquote(match["table"]), unquote(match["column"])
                if len(ends) == 2:
                    if not any(AUTOMATIC.match(table) for table, _ in ends.values()):
                        relations.append(Relation(ends["fromColumn"], ends["toColumn"]))
                    ends = {}
    return relations, tables, types


def checks_of(relations: List[Relation], tables: List[str], types: Dict[Column, str], deep: bool) -> List[Check]:
    checks = []
    for many, one in relations:
        a, b = column_dax(*many), column_dax(*one)
        place = f"{many[0]}[{many[1]}] -> {one[0]}[{one[1]}]"
        lost = f"FILTER(EXCEPT(DISTINCT({a}), DISTINCT({b})), NOT ISBLANK({a}))"
        checks.append(Check("D1", place, f'EVALUATE VAR lost = {lost} RETURN ROW("n", COUNTROWS(lost), '
                            f'"example", CONCATENATEX(TOPN({SAMPLES}, lost, {a}, ASC), {a}, ", "))', "giá trị không có ở bảng bên kia"))
        checks.append(Check("D2", place, f'EVALUATE ROW("n", COUNTROWS(FILTER({table_dax(many[0])}, ISBLANK({a}))))', "dòng để trống"))
    for table, column in dict.fromkeys(r.one for r in relations if types.get((r.one[0].casefold(), r.one[1].casefold())) == "datetime"):
        c = column_dax(table, column)
        checks.append(Check("D3", f"{table}[{column}]", f'EVALUATE ROW("n", DATEDIFF(MIN({c}), MAX({c}), DAY) + 1 - '
                            f"COUNTROWS(FILTER(DISTINCT({c}), NOT ISBLANK({c}))))", "ngày bị thiếu"))
    for table in tables:
        t = table_dax(table)
        checks.append(Check("D4", table, f'EVALUATE ROW("n", IF(ISEMPTY({t}), 1))', "bảng không có dòng nào"))
        if deep:
            checks.append(Check("D5", table, f'EVALUATE ROW("n", COUNTROWS({t}) - COUNTROWS(DISTINCT({t})))', "dòng bị lặp y hệt"))
    return checks


def run(checks: List[Check], query: Callable[[str], List[Dict[str, Any]]]) -> Tuple[List[str], List[str]]:
    """What was found, and what could not be checked."""
    found, failed = [], []
    for check in checks:
        try:
            rows = query(check.dax)
        except TimeoutError:
            raise
        except RuntimeError as error:
            failed.append(f"{check.code} {check.place}: {str(error).splitlines()[0][:200]}")
            continue
        values = list(rows[0].values()) if rows else []
        count: Optional[float] = values[0] if values else None
        if count and count > 0:
            example = f", ví dụ {values[1]}" if len(values) > 1 and values[1] else ""
            text = check.message if check.code == "D4" else f"{count:,.0f} {check.message}{example}"
            found.append(f"{check.code} {check.place}: {text}")
    return found, failed


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--deep", action="store_true", help="Also look for repeated rows.")
    parser.add_argument("--instance", help="Power BI Desktop window name (default: reportName).")
    parser.add_argument("--dax", action="store_true", help="Print the queries, run nothing.")
    args = parser.parse_args()
    try:
        config = load_config()
        model = model_folder(args.report)
        if not model:
            raise ValueError("không thấy thư mục .SemanticModel của báo cáo")
        checks = checks_of(*read_model(read_folder(model)), args.deep)
        if args.dax:
            for check in checks:
                print(f"-- {check.code} {check.place}\n{check.dax}\n")
            return 0
        with PowerBIMCPClient(readonly=True, timeout=240) as client:
            connect_to_model(client, target_name=args.instance or config["reportName"], wait_seconds=15)
            found, failed = run(checks, lambda dax: query_rows(client, dax))
    except (OSError, ConfigError, ValueError, KeyError, RuntimeError) as error:
        print(f"Không kiểm tra được: {error}", file=sys.stderr)
        return 2
    for line in found:
        print(f"  NHẮC {line}")
    for line in failed:
        print(f"  chưa kiểm tra được {line}")
    print(f"Đã chạy {len(checks) - len(failed)}/{len(checks)} phép kiểm tra, {len(found)} chỗ cần xem.")
    return 1 if found else 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
