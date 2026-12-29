"""Run every check of a report in one go, for example before handing it over (read-only).

Usage: python harness/scripts/check_all.py <Name.Report> [--live] [--all]
Structure, links, design rules, contrast, tab order, and the model as it is in the files; needs no Power BI Desktop.
--live: also the checks that ask the open report: card values, empty space, data.
Exit code: 0 = nothing to fix, 1 = something found, 2 = a check could not run.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, NamedTuple, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pbi_mcp_client  # noqa: E402
from tmdl import model_folder  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
MODEL = "check_model.py"
FILES = [("cấu trúc", "check_structure.py"), ("liên kết", "check_links.py"), ("quy tắc thiết kế", "check_report_design.py"),
         ("độ tương phản", "check_contrast.py"), ("thứ tự phím Tab", "tab_order.py")]
LIVE = [("số trên card", "check_card_values.py"), ("khoảng trống", "check_empty_space.py"), ("dữ liệu", "check_data.py")]


class Result(NamedTuple):
    name: str
    code: int
    text: str


def run(name: str, script: str, *args: str) -> Result:
    try:
        done = subprocess.run([sys.executable, str(SCRIPTS / script), *args], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=600, env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return Result(name, 2, "quá 10 phút chưa xong")
    text = (done.stdout + done.stderr).decode("utf-8", "replace").strip()
    return Result(name, done.returncode if done.returncode in (0, 1) and "Traceback (most" not in text else 2, text)


def check_the_model(report: Path) -> Result:
    folder = model_folder(report)
    if not folder:
        return Result("model", 2, "không thấy thư mục .SemanticModel của báo cáo")
    if not pbi_mcp_client.DEFAULT_MCP_EXE.is_file():
        return Result("model", 2, "chưa có powerbi-modeling-mcp.exe để đọc model")
    from extract_model import extract_full_model

    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp) / f"{folder.stem}.json"
        try:
            extract_full_model(folder.stem, file, tmdl_folder=str((folder / "definition").resolve()))
        except (OSError, RuntimeError, ValueError) as error:
            return Result("model", 2, f"không đọc được model: {error}")
        return run("model", MODEL, str(file), "--report", str(report))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--live", action="store_true", help="Also ask the report that is open in Power BI Desktop.")
    parser.add_argument("--all", action="store_true", help="Show the output of checks without findings too.")
    args = parser.parse_args()
    if not (args.report / "definition").is_dir():
        print("Cần thư mục .Report định dạng PBIR.", file=sys.stderr)
        return 2
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [pool.submit(run, name, script, str(args.report)) for name, script in FILES]
        jobs.append(pool.submit(check_the_model, args.report))
        results: List[Result] = [job.result() for job in jobs]
    if args.live:  # one after the other: they share the open report
        results += [run(name, script, str(args.report)) for name, script in LIVE]
    for result in results:
        if result.text and (args.all or result.code or "NHẮC" in result.text):
            print(f"\n## {result.name}\n{result.text}")
    print()
    for result in results:
        note: Optional[str] = {0: "có nhắc" if "NHẮC" in result.text else "ổn", 1: "CẦN XEM"}.get(result.code, "CHƯA CHẠY ĐƯỢC")
        print(f"  {result.name:<18} {note}")
    return max((2 if r.code == 2 else r.code for r in results), default=0)


if __name__ == "__main__":
    sys.exit(main())
