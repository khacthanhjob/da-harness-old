"""Keep what a script overwrites, so that one command brings it back.

Every harness script that writes a report or theme does this by itself. Before editing files by hand, use `save`.

Usage: python harness/scripts/backup.py list
       python harness/scripts/backup.py save <Name.Report | Name.SemanticModel | file> [...]
       python harness/scripts/backup.py diff [<id>]
       python harness/scripts/backup.py restore [<id>] [--apply] [--force]

list:    the backups, newest first.
save:    keep a copy of whole folders or files as they are now.
diff:    what has changed since the backup.
restore: bring the files back (preview first, then --apply). Files that did not exist before are deleted. When a file was
         changed again after the backup was made, nothing is written, unless --force. A restore can be undone as well.
Without <id>: the latest backup that is not restored yet. Backups are in the folder `backups` of `outputDir`.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_config import ConfigError, ProjectConfig, load_config  # noqa: E402

KEEP = 50  # backups; older ones are deleted
RESTORE = "restore"
SAVE = "save"
MAX_DIFF_LINES = 40


def digest(path: Path) -> Optional[str]:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def files_in(target: Path) -> List[Path]:
    """`.pbi` holds Desktop's own cache and settings."""
    if target.is_file():
        return [target]
    return sorted(p for p in target.rglob("*") if p.is_file() and ".pbi" not in p.relative_to(target).parts)


class Backup:
    """Writes files after keeping their old content. The folder is only created with the first file."""

    def __init__(self, tool: str, config: ProjectConfig, targets: Optional[List[Path]] = None) -> None:
        self.root, self.store = config.root.resolve(), config.output_dir.resolve() / "backups"
        self.folder: Optional[Path] = None
        self.manifest: Dict[str, Any] = {
            "tool": tool, "time": datetime.now().isoformat(timespec="seconds"), "restored": False,
            "targets": [self.name_of(t) for t in targets or []], "files": {},
        }

    def name_of(self, path: Path) -> str:
        try:
            return Path(os.path.relpath(path.resolve(), self.root)).as_posix()
        except ValueError:  # another drive
            return path.resolve().as_posix()

    @classmethod
    def resume(cls, tool: str, config: ProjectConfig, session: str) -> "Backup":
        """The backup that an earlier run made for the same session, or a new one."""
        backup = cls(tool, config)
        backup.manifest["session"] = session
        for name, manifest in read_backups(backup.store).items():
            if manifest.get("session") == session and not manifest["restored"]:
                backup.folder, backup.manifest = backup.store / name, manifest
                break
        return backup

    def note_change(self, path: Path) -> None:
        """Remember what somebody else wrote to a file that was kept before."""
        entry = self.manifest["files"].get(self.name_of(path))
        if entry:
            entry["after"] = digest(path)
            self._save()

    def _start(self) -> Path:
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / ".gitignore").write_text("*\n", encoding="utf-8")
        name = datetime.now().strftime("%Y%m%d-%H%M%S")
        # Always after the latest of this second: a lower number may be free because that backup was pruned.
        used = [(natural(p.name) + [1])[2] for p in self.store.glob(f"{name}*")]
        folder = self.store / (f"{name}-{max(used) + 1}" if used else name)
        folder.mkdir()
        return folder

    def _save(self) -> None:
        assert self.folder
        path = self.folder / "manifest.json"
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps(self.manifest, indent=1, ensure_ascii=False), encoding="utf-8")
        draft.replace(path)

    def keep(self, path: Path) -> Dict[str, Any]:
        """Copy the file as it is now, once."""
        if self.folder is None:
            self.folder = self._start()
        files = self.manifest["files"]
        name = self.name_of(path)
        if name not in files:
            before = digest(path)
            files[name] = {"before": before, "after": before, "copy": None}
            if before:
                # Short names: the paths inside a report are close to the limit of Windows.
                files[name]["copy"] = f"{len(files):04}{path.suffix}"
                (self.folder / files[name]["copy"]).write_bytes(path.read_bytes())
            self._save()
        return files[name]

    def write(self, path: Path, content: Union[str, bytes]) -> None:
        entry = self.keep(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        entry["after"] = digest(path)
        self._save()

    def delete(self, path: Path) -> None:
        entry = self.keep(path)
        path.unlink(missing_ok=True)
        entry["after"] = None
        self._save()

    def message(self) -> str:
        """Tell how to undo; empty if nothing was written."""
        if not self.folder:
            return ""
        prune(self.store)
        return f"The old version is backed up. Undo: python harness/scripts/backup.py restore {self.folder.name} --apply"


def drop_empty(folder: Path) -> None:
    """Remove a folder left empty, and inside a report the empty ones above it: they would look like a broken page."""
    while folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent
        if not any(p.suffix in (".Report", ".SemanticModel") for p in folder.parents):
            break


def write_file(path: Path, content: str, backup: Optional[Backup] = None) -> None:
    if backup:
        backup.write(path, content)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def read_backups(store: Path) -> Dict[str, Dict[str, Any]]:
    """Newest first."""
    paths = sorted(store.glob("*/manifest.json"), key=lambda p: natural(p.parent.name), reverse=True)
    return {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in paths}


def natural(name: str) -> List[int]:
    return [int(part) for part in name.split("-") if part.isdigit()]


def prune(store: Path) -> None:
    for name in list(read_backups(store))[KEEP:]:
        for path in (store / name).iterdir():
            path.unlink()
        (store / name).rmdir()


def pick(store: Path, name: Optional[str]) -> str:
    backups = read_backups(store)
    if name:
        if name not in backups:
            raise ValueError(f"there is no backup {name}; see them with the list command")
        return name
    found = next((n for n, b in backups.items() if not b["restored"] and b["tool"] != RESTORE), None)
    if not found:
        raise ValueError("there is no backup to restore")
    return found


class Restore:
    """What has to be done to get the files of a backup back."""

    def __init__(self, config: ProjectConfig, name: str) -> None:
        self.config, self.root = config, config.root.resolve()
        self.folder = config.output_dir.resolve() / "backups" / name
        self.manifest = json.loads((self.folder / "manifest.json").read_text(encoding="utf-8"))
        self.changes: Dict[Path, Optional[bytes]] = {}  # None = delete
        self.conflicts: List[Path] = []
        saved = self.manifest["tool"] == SAVE
        for file, entry in self.manifest["files"].items():
            path = self.root / file
            now = digest(path)
            if now == entry["before"]:
                continue
            self.changes[path] = (self.folder / entry["copy"]).read_bytes() if entry["copy"] else None
            if now != entry["after"] and not saved:
                self.conflicts.append(path)
        if saved:
            for target in self.manifest["targets"]:
                folder = self.root / target
                if folder.is_dir():
                    names = {os.path.normcase((self.root / f).resolve()) for f in self.manifest["files"]}
                    self.changes.update({p: None for p in files_in(folder)
                                         if os.path.normcase(p.resolve()) not in names})

    def apply(self) -> Backup:
        backup = Backup(RESTORE, self.config, [self.root / t for t in self.manifest["targets"]])
        for path, content in self.changes.items():
            if content is None:
                backup.delete(path)
                drop_empty(path.parent)
            else:
                backup.write(path, content)
        self.manifest["restored"] = True
        (self.folder / "manifest.json").write_text(
            json.dumps(self.manifest, indent=1, ensure_ascii=False), encoding="utf-8")
        return backup


def print_diff(restore: Restore, root: Path) -> None:
    for path, content in restore.changes.items():
        name = os.path.relpath(path, root) if path.is_relative_to(root) else str(path)
        if content is None:
            print(f"\n{name}: new file, not there at the time of the backup")
            continue
        if not path.is_file():
            print(f"\n{name}: deleted")
            continue
        try:
            old, new = (data.decode("utf-8-sig").splitlines() for data in (content, path.read_bytes()))
        except UnicodeDecodeError:
            print(f"\n{name}: changed (not a text file)")
            continue
        lines = [line for line in list(difflib.unified_diff(old, new, lineterm="", n=1))[2:]]
        print(f"\n{name}")
        for line in lines[:MAX_DIFF_LINES]:
            print(f"  {line}")
        if len(lines) > MAX_DIFF_LINES:
            print(f"  ... and {len(lines) - MAX_DIFF_LINES} more lines")


def reload_reports(paths: List[Path]) -> None:
    from desktop_bridge import apply_changes  # not needed by the scripts that only write

    folders = {next((p for p in path.parents if p.suffix in (".Report", ".SemanticModel")), None) for path in paths}
    reports = {f.with_suffix(".Report") for f in folders if f}
    for report in sorted(r for r in reports if r.is_dir()):
        print(apply_changes(report, model=report.with_suffix(".SemanticModel") in folders)[1])


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("save").add_argument("targets", nargs="+", type=Path)
    commands.add_parser("diff").add_argument("id", nargs="?")
    restoring = commands.add_parser("restore")
    restoring.add_argument("id", nargs="?")
    restoring.add_argument("--apply", action="store_true", help="Write the files.")
    restoring.add_argument("--force", action="store_true", help="Also overwrite files changed after the backup.")
    args = parser.parse_args()
    try:
        config = load_config()
        store = config.output_dir.resolve() / "backups"
        if args.command == "list":
            for name, item in read_backups(store).items():
                done = ", restored" if item["restored"] else ""
                print(f"{name}  {item['tool']:<14} {len(item['files'])} files  {', '.join(item['targets'])}{done}")
            return 0
        if args.command == "save":
            backup = Backup(SAVE, config, args.targets)
            files = [path for target in args.targets for path in files_in(target)]
            if not files:
                raise ValueError("there are no files to back up")
            for path in files:
                backup.keep(path)
            print(f"Saved {len(files)} files.")
            print(backup.message())
            return 0
        name = pick(store, args.id)
        restore = Restore(config, name)
        print(f"Backup {name} ({restore.manifest['tool']}): {len(restore.changes)} files differ from now")
        if args.command == "diff":
            print_diff(restore, config.root.resolve())
            return 0
        for path, content in restore.changes.items():
            print(f"  {'delete ' if content is None else 'restore'} {os.path.relpath(path) if path.is_relative_to(Path.cwd()) else path}")
        if restore.conflicts:
            print("\nThese files were changed again after the backup; restoring loses those changes:", file=sys.stderr)
            for path in restore.conflicts:
                print(f"  {path}", file=sys.stderr)
            if not args.force:
                print("Nothing written. Look at them with the diff command; to restore anyway, add --force.", file=sys.stderr)
                return 1
        if not restore.changes:
            return 0
        if not args.apply:
            print("Preview only, nothing written. Add --apply to restore.")
            return 0
        message = restore.apply().message()
        print(f"Restored {len(restore.changes)} files.\n{message}")
        if config["autoReload"]:
            reload_reports(list(restore.changes))
    except (OSError, ConfigError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
