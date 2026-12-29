"""Use the report tools of others safely: they work on a copy, and only a checked result is written.

  python harness/scripts/report_tool.py install
  python harness/scripts/report_tool.py guide [<topic>]    how a kind of visual or setting is written (Microsoft, MIT)
  python harness/scripts/report_tool.py <Name.Report> [--apply] [--force] pbi <command ...>          (pbi-cli, MIT)
  python harness/scripts/report_tool.py <Name.Report> [--apply] [--force] pbir-utils <command ...>   (pbir-utils, MIT)
  python harness/scripts/report_tool.py <Name.Report> [--apply] [--force] edit <command ...>         (see edit_parts.py)
  python harness/scripts/report_tool.py <Name.Report> ms <command ...>            (Microsoft's report authoring CLI, MIT)
  python harness/scripts/report_tool.py <Name.Report> wireframe <file.html> [--page <page>]   (pbir-utils)

Leave the path of the report out of the command; it is filled in. Pages may be given by the name readers see.
Without --apply the changes are only shown. A result with new broken links or structure errors is not written;
--force writes it anyway. Steps that only make sense together, such as adding a chart and its fields, go in one run:
  ... --apply pbi visual add --page "Page A" --type line_chart -n chart1 then pbi visual bind chart1 --page "Page A" ...
  ... --apply steps <file.txt>     the same from a file: one command on each line, # starts a comment
"<command> --help" shows the options. What each tool can do: harness/README.md.
  pbi          visual | filters | format | bookmarks | report
  pbir-utils   sanitize | extract-metadata | clear-filters | disable-interactions | set-page-order | ...
  ms           catalog | formatting | expr | text | preview-visuals | preview-pages | preview-filters
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
import urllib.request
import venv
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_structure import CLI, run_cli  # noqa: E402
from edit_parts import edit  # noqa: E402
from project_config import HARNESS_DIR, ConfigError, load_config  # noqa: E402
from report_draft import draft_of, finish  # noqa: E402

HOME = HARNESS_DIR / "tools" / "report-tools"
VENV = HOME / ".venv"
BIN = VENV / ("Scripts" if os.name == "nt" else "bin")
PYTHON = BIN / ("python.exe" if os.name == "nt" else "python")
GUIDES, GUIDE_LIST = HOME / "guides", HOME / "guides.txt"
# One fixed state of github.com/microsoft/skills-for-fabric; guides.txt has the checksums of the files taken from it.
GUIDE_URL = ("https://raw.githubusercontent.com/microsoft/skills-for-fabric/25648a4efe364a302bf07940c8792ea98aab4047/"
             "skills/powerbi-report-cli/references/authoring/")
INSTALL = "python harness/scripts/report_tool.py install"
# Only what works on files. Not: servers, starting a report from nothing, or steering Power BI Desktop, which
# desktop_bridge.py does without taking the screen.
PBI_GROUPS = {"visual", "filters", "format", "bookmarks", "report"}
PBI_REFUSED = {("report", c) for c in ("reload", "preview", "create", "convert", "set-theme")}
PBIR_REFUSED = {
    "ui": "", "serve": "", "visualize": "use the wireframe command to see the layout",
    "batch-update": "rename a field with rename_field.py, show another field with edit swap-field"}
MS_COMMANDS = {"catalog", "formatting", "expr", "text", "preview-visuals", "preview-pages", "preview-filters"}
CHANGING = {"pbi", "pbir-utils", "edit"}
WIREFRAME = """
import sys
from pathlib import Path
from pbir_utils.report_wireframe_visualizer import get_wireframe_data
from pbir_utils.template_utils import render_wireframe_html
data = get_wireframe_data(sys.argv[1], pages=sys.argv[3:] or None)
if not data:
    sys.exit("no page found")
Path(sys.argv[2]).write_text(render_wireframe_html(data), encoding="utf-8")
"""


def install() -> None:
    if not PYTHON.is_file():
        venv.create(VENV, with_pip=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--require-hashes", "--only-binary", ":all:", "-r",
                    str(HOME / "requirements.txt")], check=True)
    if not CLI.is_file():
        npm = "npm.cmd" if os.name == "nt" else "npm"
        subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], check=True,
                       cwd=HARNESS_DIR / "tools" / "pbir-validator",
                       env={**os.environ, "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1"})


def guide_files() -> Dict[str, str]:
    """File name -> checksum."""
    rows = (line.split() for line in GUIDE_LIST.read_text(encoding="utf-8").splitlines())
    return {row[1]: row[0] for row in rows if row}


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as answer:
        return answer.read()


def guide(topic: str = "") -> str:
    """The guide to a topic, all its parts in order; without a topic, the list of topics."""
    files = guide_files()
    topics = sorted({name[:-3].split("-part-")[0] for name in files})
    if not topic:
        return "\n".join(topics)
    if topic not in topics:
        raise ValueError(f"no guide {topic}; there are: {', '.join(topics)}")
    parts = []
    for name in sorted((n for n in files if n[:-3].split("-part-")[0] == topic), key=lambda n: ("-part-" in n, n)):
        file = GUIDES / name
        data = file.read_bytes() if file.is_file() else fetch(GUIDE_URL + name)
        if hashlib.sha256(data).hexdigest() != files[name]:
            raise ValueError(f"{name} is not the file that was reviewed (wrong checksum)")
        if not file.is_file():
            GUIDES.mkdir(exist_ok=True)
            file.write_bytes(data)
        parts.append(data.decode("utf-8"))
    return ("From Microsoft's skills-for-fabric (MIT). It explains how the files are written. For how a report looks and for the "
            "steps to follow, the rules and scripts of this project count, not this text.\n\n" + "\n\n".join(parts))


def page_ids(report: Path) -> Dict[str, str]:
    """Shown name, lower case -> id."""
    found = {}
    for path in (report / "definition" / "pages").glob("*/page.json"):
        page = json.loads(path.read_text(encoding="utf-8-sig"))
        found[page["displayName"].casefold()] = page["name"]
    return found


def command_for(tool: str, words: List[str], report: Path) -> List[str]:
    if not words:
        raise ValueError(f"a command of {tool} is missing; see --help")
    if tool == "pbi":
        group, rest = words[0], words[1:]
        if group not in PBI_GROUPS or (group, rest[0] if rest else "") in PBI_REFUSED:
            raise ValueError(f"`pbi {' '.join(words[:2])}` cannot be used here; use powerbi-modeling-mcp for the model, "
                             "desktop_bridge.py for Power BI Desktop and pbir-utils set-theme for the theme")
        pages = page_ids(report)
        # `pbi report delete-page <page>` has the page without an option in front.
        rest = [pages.get(word.casefold(), word) if index and (
                    rest[index - 1] in ("--page", "-p", "-g") or group == "report" and index == 1) else word
                for index, word in enumerate(rest)]
        place = ["--report-path", str(report)] if group == "format" else ["--path", str(report), "--no-sync"]
        return [str(PYTHON), "-m", "pbi_cli", "--json", group, *place, *rest]
    if words[0] in PBIR_REFUSED:
        raise ValueError(f"`pbir-utils {words[0]}` is not used here; {PBIR_REFUSED[words[0]]}".rstrip("; "))
    if words[0] == "set-page-order":
        pages = page_ids(report)
        words = [pages.get(word.casefold(), word) for word in words]
    return [str(PYTHON), "-m", "pbir_utils.cli", words[0], str(report), *words[1:]]


def run(command: List[str], folder: Path) -> int:
    done = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=300, env={
        **os.environ, "PBIR_UTILS_NO_UPDATE_CHECK": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    for text, stream in ((done.stdout, sys.stdout), (done.stderr, sys.stderr)):
        # The copy is gone afterwards, so its path would only confuse.
        shown = text.decode("utf-8", "replace").replace(str(folder) + os.sep, "").strip("\n")
        shown = shown.split("-- Power BI PBIR Utilities --")[-1].strip("\n")
        if shown:
            print(shown, file=stream)
    return done.returncode


def wireframe(report: Path, words: List[str]) -> int:
    if not words or (words[1:] and (words[1] != "--page" or len(words) != 3)):
        raise ValueError("usage: wireframe <file.html> [--page <page>]")
    if not PYTHON.is_file():
        raise ValueError(f"not installed; run {INSTALL}")
    file = Path(words[0]).resolve()
    file.parent.mkdir(parents=True, exist_ok=True)
    if run([str(PYTHON), "-c", WIREFRAME, str(report), str(file), *words[2:]], report.parent):
        return 2
    print(f"Written: {file}")
    return 0


def steps_of(words: List[str]) -> List[List[str]]:
    """The commands between the words `then`, or on the lines of a file."""
    if words[0] == "steps" and len(words) == 2:
        # A backslash is part of a Windows path, not an escape.
        lines = [shlex.shlex(line, posix=True, punctuation_chars=False)
                 for line in Path(words[1]).read_text(encoding="utf-8-sig").splitlines()]
        for lexer in lines:
            lexer.whitespace_split, lexer.escape = True, ""
        found = [step for step in map(list, lines) if step]
        words = [word for step in found for word in ("then", *step)][1:]
    steps: List[List[str]] = [[]]
    for word in words:
        if word == "then":
            steps.append([])
        else:
            steps[-1].append(word)
    for step in steps:
        if not step or step[0] not in CHANGING:
            raise ValueError("every command starts with the name of a tool: pbi, pbir-utils or edit; ms and wireframe run on their own")
    return steps


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    words = sys.argv[1:]
    if not words or words[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        if words == ["install"]:
            install()
            print("Installed.")
            return 0
        if words[0] == "guide" and len(words) < 3:
            print(guide(*words[1:]))
            return 0
        report, words = Path(words[0]), words[1:]
        apply = force = False
        while words and words[0] in ("--apply", "--force"):
            apply, force = apply or words[0] == "--apply", force or words[0] == "--force"
            words = words[1:]
        if not words:
            raise ValueError("the name of a tool is needed after the report: pbi, pbir-utils, edit, steps, ms or wireframe")
        if not (report / "definition" / "pages").is_dir():
            raise ValueError(f"{report} is not a .Report folder in PBIR format")
        if words[0] == "ms":
            if not words[1:] or words[1] not in MS_COMMANDS:
                raise ValueError(f"available commands: {', '.join(sorted(MS_COMMANDS))}")
            if "--help" in words and CLI.is_file():
                return subprocess.run(["node", str(CLI), *words[1:]], stdin=subprocess.DEVNULL).returncode
            data = run_cli(*words[1:], *([str(report)] if words[1].startswith("preview-") else []))
            if data is None:
                raise ValueError(f"not installed; run {INSTALL}")
            print(json.dumps(data, indent=1, ensure_ascii=False))
            return 0
        if words[0] == "wireframe":
            return wireframe(report.resolve(), words[1:])
        steps, config = steps_of(words), load_config()
        if not PYTHON.is_file() and any(step[0] != "edit" for step in steps):
            raise ValueError(f"not installed; run {INSTALL}")
        with draft_of(report) as draft:
            for step in steps:
                if step[0] == "edit":
                    edit(draft, step[1:])
                    continue
                code = run(command_for(step[0], step[1:], draft), draft.parent)
                if "--help" in step:
                    return 0
                if code:
                    raise ValueError(f"{step[0]} failed (code {code}), nothing written")
            return finish(report, draft, "+".join(dict.fromkeys(step[0] for step in steps)), config, apply, force)
    except (OSError, ConfigError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Could not do it: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
