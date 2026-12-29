"""Runs by itself when Claude Code edits a file of a report or model (see templates/settings.json).

Before the edit: keeps the file as it is, one backup per session, so that backup.py can undo hand edits as well.
After the edit:  checks the structure of the file and tells Claude about errors that this session has added.
It never blocks an edit, and stays silent when it cannot check.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

SKIPPED = {".pbi"}


def project_folder(path: Path) -> Optional[Path]:
    """The .Report or .SemanticModel folder a file is in."""
    if SKIPPED & set(path.parts):
        return None
    return next((p for p in path.parents if p.suffix in (".Report", ".SemanticModel")), None)


def errors_after(path: Path, folder: Path, since: Optional[str], config: Any) -> List[str]:
    from check_model import ERROR
    from check_structure import model_problems, new_problems, problems_of
    from old_state import old_report

    if folder.suffix == ".Report":
        def check(report: Path) -> list:
            return problems_of(report, with_model=False)[0]
        report = folder
    else:
        def check(report: Path) -> list:
            model = report.with_name(folder.name)
            return model_problems(model, model.parent) if model.is_dir() else []
        report = folder.with_suffix(".Report")
        if not report.is_dir():
            return []
    problems = check(report)
    if since and problems:
        with old_report(report, since, config) as old:
            problems = new_problems(check(old), problems)
    name = path.relative_to(folder.parent).as_posix()
    return [f"{p.code}: {p.message}" for p in problems if p.level == ERROR and p.file == name]


def handle(event: Dict[str, Any]) -> List[str]:
    from backup import Backup
    from project_config import load_config

    path = Path(event.get("tool_input", {}).get("file_path") or "")
    if not path.is_absolute():
        path = Path(event.get("cwd") or ".") / path
    path = path.resolve()
    folder = project_folder(path)
    if not folder:
        return []
    config = load_config(folder)
    backup = Backup.resume("claude", config, event.get("session_id") or "")
    if event.get("hook_event_name") == "PreToolUse":
        if not backup.manifest["targets"]:
            backup.manifest["targets"] = [backup.name_of(folder)]
        backup.keep(path)
        backup.message()  # also drops the oldest backups
        return []
    backup.note_change(path)
    return errors_after(path, folder, backup.folder.name if backup.folder else None, config)


def main() -> int:
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        errors = handle(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception as error:  # noqa: BLE001 - a broken check must not get in the way of the work
        print(f"edit_check: {error}", file=sys.stderr)
        return 0
    if errors:
        print("The file just edited has new structure errors:\n" + "\n".join(f"- {e}" for e in errors[:10]), file=sys.stderr)
        return 2  # shown to Claude; the edit stays
    return 0


if __name__ == "__main__":
    sys.exit(main())
