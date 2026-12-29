"""Change a report on a copy first; only a copy without new broken links or structure errors goes back to the report."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from backup import Backup, drop_empty, files_in
from check_links import check_links, load_names
from check_model import ERROR
from check_structure import new_problems, print_problems, problems_of
from desktop_bridge import UNSAVED, apply_changes
from old_state import copy_folder, folders_of
from project_config import ProjectConfig
from rename_field import has_unsaved
from report_parts import load_parts
from what_changed import changes, print_changes


@contextmanager
def draft_of(report: Path) -> Iterator[Path]:
    """A copy of the .Report with its model next to it, deleted afterwards."""
    folders = folders_of(report)
    base = Path(os.path.commonpath([f.parent for f in folders]))
    with tempfile.TemporaryDirectory() as temp:
        # The real path: on some computers the temp folder is a link or a short name.
        target = Path(temp).resolve()
        for folder in folders:
            copy_folder(folder, target / folder.relative_to(base))
        for project in folders[0].parent.glob("*.pbip"):
            place = target / project.relative_to(base)
            place.write_bytes(project.read_bytes())
        yield target / folders[0].relative_to(base)


def as_json(content: bytes) -> Any:
    try:
        return json.loads(content.decode("utf-8-sig"))
    except ValueError:
        return None


def changed_files(report: Path, draft: Path) -> Dict[Path, Optional[bytes]]:
    """Files of the report and its model -> new content; None = deleted. JSON that only looks different is left out."""
    found: Dict[Path, Optional[bytes]] = {}
    for old, new in zip(folders_of(report), folders_of(draft)):
        before = {p.relative_to(old): p for p in files_in(old)}
        after = {p.relative_to(new): p for p in files_in(new)}
        for name, path in after.items():
            content = path.read_bytes()
            previous = before[name].read_bytes() if name in before else None
            if content == previous:
                continue
            if path.suffix in (".json", ".pbir"):
                data = as_json(content)
                if data is not None:
                    if previous is not None and data == as_json(previous):
                        continue
                    content = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            found[old / name] = content
        found.update({old / name: None for name in before if name not in after})
    return found


def broken_links(report: Path) -> set:
    return {(code, item) for level, code, _, items in check_links(load_parts(report), load_names(report, None))
            if level == ERROR for item in items}


def finish(report: Path, draft: Path, tool: str, config: ProjectConfig, apply: bool, force: bool = False) -> int:
    """Show what the draft changes, check it, and write it with --apply. Returns the exit code."""
    report = report.resolve()
    files = changed_files(report, draft)
    if not files:
        print("Nothing changed.")
        return 0
    try:
        found: List[str] = changes(report, draft)
        links = broken_links(draft) - broken_links(report)
    except (ValueError, KeyError) as error:
        raise ValueError(f"the result cannot be read any more, nothing written: {error}") from error
    print_changes(found)
    print(f"  ({len(files)} files)")
    problems = new_problems(problems_of(report)[0], problems_of(draft)[0])
    for code, item in sorted(links):
        print(f"  {ERROR} {code} {item}")
    print_problems(problems, False)
    if (links or any(p.level == ERROR for p in problems)) and not force:
        print("This change breaks the report, so nothing was written.", file=sys.stderr)
        return 1
    if not apply:
        print("Preview only, nothing written. Add --apply to write.")
        return 0
    if config["autoReload"] and has_unsaved(report):
        print(UNSAVED, file=sys.stderr)
        return 1
    backup = Backup(tool, config, folders_of(report))
    for path, content in files.items():
        if content is None:
            backup.delete(path)
            drop_empty(path.parent)
        else:
            backup.write(path, content)
    print(f"Written: {len(files)} files.\n{backup.message()}")
    if config["autoReload"]:
        print(apply_changes(report, model=any(not p.is_relative_to(report) for p in files))[1])
    return 0
