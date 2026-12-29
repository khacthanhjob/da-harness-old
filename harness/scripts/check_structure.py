"""Check that the files of a .pbip project are built the way Power BI Desktop expects, before it opens them (read-only).

Usage: python harness/scripts/check_structure.py <Name.Report> [--since <commit | backup id | latest>] [--all]

Report: Microsoft's own validator (visual types, field roles, formatting names, official schemas) when it is installed:
  npm ci --prefix harness/tools/pbir-validator --ignore-scripts
It needs Node.js 20 and, for the schemas, a connection to developer.microsoft.com. Without it only the basics are checked.
Model (TMDL):
  T1  a table, or a name within one table, or a measure name, that exists twice
  T2  a formula or relationship that names a table, column or measure the model does not have
  T3  a password or token written in a query. The value is never printed
  T4  a description on a relationship, which keeps Power BI from opening the model
  T5  Microsoft's modeling server cannot read the model, so Power BI cannot either
Files:
  NAME  a page folder that Power BI skips without a word, or a path that is too long for Windows
  DATA  the data or personal settings of Desktop are in git; a query change that is waiting in Desktop
  FILE  pictures and themes that report.json names and that are missing, or that are there without being named
Microsoft's validator also objects to things that work in Desktop. That is why only problems that are new since the
last commit count; --since compares with something else, --all shows everything. A report outside git: everything.
Exit code: 0 = no new errors, 1 = new errors, 2 = could not check.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pbi_mcp_client  # noqa: E402
from check_model import ERROR, WARN  # noqa: E402
from old_state import is_committed, old_report  # noqa: E402
from project_config import HARNESS_DIR, ConfigError, load_config  # noqa: E402
from tmdl import DAX, M, NAME, Names, model_folder, names_in, read_dax, read_folder, scan, unquote  # noqa: E402

CLI = HARNESS_DIR / "tools/pbir-validator/node_modules/@microsoft/powerbi-report-authoring-cli/dist/cli.js"
MAX_PATH = 260
INSTALL = "npm ci --prefix harness/tools/pbir-validator --ignore-scripts"
BASIC = "BASIC"  # also found by Microsoft's tool
UNREACHABLE = "PBIR_SCHEMA_UNREACHABLE"
# Names that DAX functions give to columns by themselves: GENERATESERIES, CALENDAR, { ... }, ROW.
MADE_BY_DAX = re.compile(r"value\d*|date|@.*", re.IGNORECASE)
SECRET = re.compile(
    r"""(?i)(?:\b(?:password|pwd|passwd|client_?secret|api_?key|access_?token|accountkey|sharedaccesskey)\b\s*"?\]?\s*=\s*"?"""
    r"""(?P<value>[^\s"&;,\])]{6,})|\bbearer\s+(?P<token>[A-Za-z0-9._~+/-]{16,}))""")


class Problem(NamedTuple):
    level: str
    code: str
    file: str  # relative to the folder above the report
    message: str


def run_cli(*args: str, timeout: float = 60) -> Optional[Dict[str, Any]]:
    """The `data` of Microsoft's tool; None if it is not installed."""
    node = shutil.which("node")
    if not node or not CLI.is_file():
        return None
    # Node does not use the proxy of the system by itself.
    done = subprocess.run([node, str(CLI), *args], capture_output=True, timeout=timeout,
                          env={"NODE_USE_ENV_PROXY": "1", **os.environ})
    try:
        answer = json.loads(done.stdout or done.stderr)
    except ValueError as error:
        raise RuntimeError(f"Microsoft's tool reports an error: {done.stderr.decode('utf-8', 'replace')[:300]}") from error
    if "data" not in answer:
        raise RuntimeError(f"Microsoft's tool reports an error: {json.dumps(answer, ensure_ascii=False)[:300]}")
    return answer["data"]


def short(path: Path, base: Path) -> str:
    return path.relative_to(base).as_posix() if path.is_relative_to(base) else str(path)


def microsoft_problems(report: Path) -> Optional[List[Problem]]:
    data = run_cli("validate", str(report))
    if data is None:
        return None
    base = report.parent
    found = []
    for code, group in data.get("diagnostics", {}).items():
        level = ERROR if group["severity"] == "error" else WARN
        for item in group["items"]:
            file = item.get("file") or ""
            message = item["message"].replace(f": {file}", "") if file else item["message"]
            if code == "PBIR_THEME_FILE_NAME_MISMATCH":
                names = re.findall(r'"([^"]+)"', message)
                if len({name.removesuffix(".json") for name in names if name != "name"}) == 1:
                    continue  # only ".json" is different: Power BI Desktop writes it like this itself
            found.append(Problem(level, code, short(Path(file), base) if file else "", message.replace(str(base) + os.sep, "")))
    return found


def basic_problems(report: Path) -> List[Problem]:
    """What can be seen without Microsoft's tool."""
    base, found = report.parent, []

    def add(path: Path, message: str, code: str = BASIC) -> None:
        found.append(Problem(ERROR, code, short(path, base), message))

    contents: Dict[Path, Any] = {}
    for path in sorted([*report.rglob("*.json"), *report.glob("*.pbir")]):
        if ".pbi" in path.relative_to(report).parts:
            continue
        try:
            contents[path] = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            add(path, f"not valid JSON: {error}", "JSON")
    pages = report / "definition" / "pages"
    known = set()
    for folder in sorted(p for p in pages.glob("*") if any(p.rglob("*.json"))):
        if not re.fullmatch(r"[\w-]{1,50}", folder.name):
            add(folder, "the name of a page folder may only have letters, digits, _ and -; Power BI ignores this page", "NAME")
        page = contents.get(folder / "page.json")
        if page is None:
            if not (folder / "page.json").is_file():
                add(folder, "the page folder has no page.json")
            continue
        known.add(page.get("name"))
        names: Counter[str] = Counter()
        for path in sorted(folder.glob("visuals/*/visual.json")):
            item = contents.get(path)
            if item is None:
                continue
            names[item.get("name")] += 1
            if names[item.get("name")] == 2:
                add(path, f"two visuals named {item.get('name')}")
            position = item.get("position")
            if not isinstance(position, dict) or not all(
                    isinstance(position.get(k), (int, float)) for k in ("x", "y", "width", "height")):
                add(path, "position or size is missing")
    order = contents.get(pages / "pages.json", {})
    for name in order.get("pageOrder", []):
        if name not in known:
            add(pages / "pages.json", f"the page order names a page that does not exist: {name}")
    return found


def missing_names(text: str, names: Names) -> Iterator[str]:
    """Tables, columns and measures of a DAX formula that the model does not have."""
    everything = {n for t in names.values() for n in (*t.columns, *t.measures)}
    dax = read_dax(text, set(names))
    for item in dax.names:
        name = item.name.casefold()
        if item.kind == "table":
            if name not in names:
                yield f"there is no table '{item.name}'"
        elif text[item.start - 1:item.start] == ".":
            continue  # a level of an automatic date table
        elif item.table is not None:
            table = names.get(item.table.casefold())
            # A measure may be written with the name of any table in front.
            if table and name not in table.columns and not any(name in t.measures for t in names.values()):
                yield f"there is no {item.table}[{item.name}]"
        elif name not in everything and name not in dax.literals and not MADE_BY_DAX.fullmatch(name):
            yield f"there is no [{item.name}]"


def model_problems(model: Path, base: Path) -> List[Problem]:
    texts = read_folder(model)
    names, found = names_in(texts), []
    seen: Dict[Tuple[str, ...], str] = {}
    for path, text in texts.items():
        file = short(path, base)
        if path.parent.name == "cultures":
            continue
        lines, formulas = scan(text)
        # A relationship cannot have a description, and Power BI then refuses to open the whole model.
        for match in re.finditer(r"(?m)^[ \t]*///.*\r?\n(?=[ \t]*relationship\b)", text):
            found.append(Problem(ERROR, "T4", file, f"a /// description in front of a relationship keeps the model from opening: {match.group().strip()[:80]}"))
        for line in lines:
            if line.is_ref:
                continue
            if line.name and line.kind in ("table", "measure", "column"):
                # Measures share one list of names in the whole model, and one with the columns of their table.
                keys = [("table", line.name)] if line.kind == "table" else [(line.table, line.name)]
                if line.kind == "measure":
                    keys.append(("measure", line.name))
                if any(tuple(k.casefold() for k in key) in seen for key in keys):
                    found.append(Problem(ERROR, "T1", file, f"{line.kind} {line.name} exists twice"))
                seen.update({tuple(k.casefold() for k in key): line.name for key in keys})
            elif line.kind in ("fromColumn", "toColumn"):
                match = re.fullmatch(rf"(?P<table>{NAME})\.(?P<column>.+)", text[line.start:line.end].strip())
                table = names.get(unquote(match["table"]).casefold()) if match else None
                if match and (table is None or unquote(match["column"]).casefold() not in table.columns):
                    found.append(Problem(ERROR, "T2", file, f"the relationship uses a column that does not exist: {match.group()}"))
        for formula in formulas:
            body = text[formula.start:formula.end]
            if formula.language == DAX:
                for problem in dict.fromkeys(missing_names(body, names)):
                    found.append(Problem(ERROR, "T2", file, f"{formula.owner}: {problem}"))
            elif formula.language == M and SECRET.search(body):
                found.append(Problem(ERROR, "T3", file, f"{formula.owner}: seems to have a password or access token written in the query"))
    return found


def opening_problem(model: Path, base: Path) -> Optional[Problem]:
    """Let Microsoft's modeling server read the files as Power BI would; needs no open Power BI Desktop."""
    if not pbi_mcp_client.DEFAULT_MCP_EXE.is_file() or not (model / "definition").is_dir():
        return None
    try:
        with pbi_mcp_client.PowerBIMCPClient(readonly=True) as client:
            request = {"operation": "ConnectFolder", "folderPath": str((model / "definition").resolve())}
            client.call_tool("connection_operations", {"request": request})
    except TimeoutError:
        return None
    except (OSError, RuntimeError) as error:
        text = str(error).split(", 'operation':")[0].replace("\\n", " ").replace("\\t", " ")
        if "ConnectFolder" not in text and "TMDL" not in text.upper():
            return None  # the server itself did not start
        return Problem(ERROR, "T5", short(model, base), f"Power BI cannot open this model: {' '.join(text.split())[:500]}")
    return None


def resource_problems(report: Path, base: Path) -> List[Problem]:
    """Files that report.json names and that are not there, and the other way round."""
    settings = report / "definition/report.json"
    data = json.loads(settings.read_text(encoding="utf-8-sig"))
    folder, found = report / "StaticResources", []
    named = {(folder / p["name"] / i["path"]) for p in data.get("resourcePackages", [])
             if p.get("name") and p.get("type") != "CustomVisual" for i in p.get("items", []) if i.get("path")}
    for path in sorted(named):
        if not path.is_file():
            found.append(Problem(ERROR, "FILE", short(settings, base), f"missing file {short(path, folder)}"))
    known = {str(p).casefold() for p in named}
    for path in sorted((folder / "RegisteredResources").glob("*")):
        if path.is_file() and str(path).casefold() not in known:
            found.append(Problem(WARN, "FILE", short(path, base), "the file is not named in report.json, so Power BI does not see it"))
    return found


def folder_problems(report: Path, base: Path) -> List[Problem]:
    """What Power BI ignores or trips over without saying so."""
    found = []
    for page in sorted((report / "definition/pages").glob("*/page.json")):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", page.parent.name):
            found.append(Problem(ERROR, "NAME", short(page, base), "Power BI skips this page: the folder name may only have letters, digits, _ and -"))
    model = model_folder(report)
    folders = [folder for folder in (report, model) if folder]
    longest = max((path for folder in folders for path in folder.rglob("*")), key=lambda path: len(str(path)), default=report)
    if len(str(longest)) >= MAX_PATH:
        found.append(Problem(WARN, "NAME", short(longest, base), f"path of {len(str(longest))} characters; Windows allows {MAX_PATH - 1}. Use a shorter folder"))
    if model and (model / ".pbi/unappliedChanges.json").is_file():
        found.append(Problem(WARN, "DATA", short(model, base), "query changes are waiting to be applied in Power BI Desktop and win over changes made in the files"))
    listed = subprocess.run(["git", "ls-files", "-z", "--", *map(str, folders)], cwd=base, capture_output=True) if shutil.which("git") else None
    for name in listed.stdout.decode("utf-8", "replace").split("\0") if listed and not listed.returncode else []:
        if name.endswith((".pbi/cache.abf", ".pbi/localSettings.json")):
            found.append(Problem(WARN, "DATA", name, "is in git, but holds " + ("the data of the report" if name.endswith("abf") else "personal settings")))
    return found


def problems_of(report: Path, with_model: bool = True, with_report: bool = True) -> Tuple[List[Problem], bool]:
    """All problems, and whether Microsoft's validator was used."""
    report = report.resolve()
    found = basic_problems(report) if with_report else []
    broken = any(p.code == "JSON" for p in found)  # then theirs would only repeat it
    theirs = microsoft_problems(report) if with_report and not broken else []
    if theirs is not None and not broken:
        found = [p for p in found if p.code != BASIC]  # theirs would only repeat it
    if with_report and not broken:
        found += resource_problems(report, report.parent) + folder_problems(report, report.parent)
    model = model_folder(report) if with_model else None
    if model:
        found += model_problems(model, report.parent)
    return found + (theirs or []), theirs is not None


def new_problems(before: List[Problem], after: List[Problem]) -> List[Problem]:
    """A property that the report already has elsewhere works in Desktop, so it is no news in one more visual."""
    def unread(problems: List[Problem]) -> set:
        return {url for p in problems if p.code == UNREACHABLE for url in re.findall(r'https://[^\s"]+', p.message)}

    if unread(before) - unread(after):
        # A schema that could only be fetched the second time: its errors may be old ones.
        after = [p for p in after if p.code != "PBIR_SCHEMA_VALIDATION_ERROR"]
    left = Counter(before)
    usual = {(p.code, p.message) for p in before
             if p.level == WARN or p.code == "PBIR_SCHEMA_VALIDATION_ERROR" or p.code.startswith("PBIR_FORMATTING")}
    found = []
    for problem in after:
        if left[problem]:
            left[problem] -= 1
        elif problem.code != UNREACHABLE and (problem.code, problem.message) not in usual:
            found.append(problem)
    return found


def print_problems(problems: List[Problem], show_all: bool) -> None:
    groups: Dict[Tuple[str, str], List[Problem]] = {}
    for problem in sorted(problems, key=lambda p: p.level != ERROR):
        groups.setdefault((problem.level, problem.code), []).append(problem)
    for (level, code), items in groups.items():
        print(f"  {level:<5} {code} ({len(items)})")
        for item in items if show_all else items[:5]:
            print(f"         - {item.message}\n           {item.file}")
        if not show_all and len(items) > 5:
            print(f"         ... and {len(items) - 5} more (add --all to see everything)")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--since", help="A git commit, a backup id, or latest = the newest backup. Default: the last commit.")
    parser.add_argument("--all", action="store_true", help="Every problem, also the ones that were there before.")
    args = parser.parse_args()
    try:
        config = load_config()
        if not (args.report / "definition").is_dir():
            raise ValueError("a .Report folder in PBIR format is needed; save a .pbix file as .pbip first")
        problems, complete = problems_of(args.report)
        since = args.since or ("HEAD" if not args.all and is_committed(args.report) else None)
        if since:
            with old_report(args.report, since, config) as old:
                problems = new_problems(problems_of(old)[0], problems)
        model = model_folder(args.report)
        refused = opening_problem(model, args.report.resolve().parent) if model else None
        problems += [refused] if refused else []
    except (OSError, ConfigError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        return 2
    print_problems([p for p in problems if p.code != UNREACHABLE], args.all)
    if not complete:
        print(f"  WARN Microsoft's validator is not installed, so only the basics were checked: {INSTALL}")
    elif any(p.code == UNREACHABLE for p in problems):
        print("  WARN some of Microsoft's schemas could not be fetched, so that part was not checked")
    errors = sum(p.level == ERROR for p in problems)
    print(f"Total: {errors} structure errors" + (f" new since {since}" if since else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
