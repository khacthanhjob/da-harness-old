"""A copy of a report and its model as they were before, to compare with: from git or from the harness's backups."""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, List, Optional

from backup import natural, read_backups
from project_config import ProjectConfig
from tmdl import model_folder

LATEST = "latest"


def folders_of(report: Path) -> List[Path]:
    report = report.resolve()
    model = model_folder(report)
    return [report, *([model] if model else [])]


def git(folder: Path, *args: str) -> Optional[bytes]:
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def is_committed(report: Path) -> bool:
    return bool(git(report, "ls-tree", "HEAD", "--", "."))


def before_backup(config: ProjectConfig, since: str) -> Dict[Path, Optional[bytes]]:
    """Content of every file that this backup or a later one kept; None = did not exist."""
    store = config.output_dir.resolve() / "backups"
    backups = read_backups(store)
    if since == LATEST:
        since = next(iter(backups), "")
    if since not in backups:
        raise ValueError(f"there is no backup or git revision {since or LATEST}")
    root, found = config.root.resolve(), {}
    for name, manifest in backups.items():  # newest first, so the oldest content wins
        if natural(name) >= natural(since):
            for file, entry in manifest["files"].items():
                copy = store / name / entry["copy"] if entry["copy"] else None
                found[(root / file).resolve()] = copy.read_bytes() if copy else None
    return found


def copy_folder(source: Path, target: Path) -> None:
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".pbi"), dirs_exist_ok=True)


@contextmanager
def old_report(report: Path, since: str, config: ProjectConfig) -> Iterator[Path]:
    """`since`: a backup id, "latest" for the newest backup, or a git commit. The copy is deleted afterwards."""
    folders = folders_of(report)
    base = Path(os.path.commonpath([f.parent for f in folders]))
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp)
        is_git = since != LATEST and git(report, "rev-parse", "--verify", "--quiet", f"{since}^{{commit}}")
        if is_git and since not in read_backups(config.output_dir.resolve() / "backups"):
            for folder in folders:
                # From inside the folder, so that the archive has paths relative to it.
                content = git(folder, "archive", "--format=tar", since)
                if content is None:
                    if folder == folders[0]:
                        raise ValueError(f"{since} does not have this report")
                    continue
                place = target / folder.relative_to(base)
                place.mkdir(parents=True, exist_ok=True)
                with tarfile.open(fileobj=io.BytesIO(content)) as archive:
                    archive.extractall(place, filter="data")
        else:
            changes = before_backup(config, since)
            for folder in folders:
                copy_folder(folder, target / folder.relative_to(base))
            for path, content in changes.items():
                if any(path.is_relative_to(f) for f in folders):
                    place = target / path.relative_to(base)
                    if content is None:
                        place.unlink(missing_ok=True)
                    else:
                        place.parent.mkdir(parents=True, exist_ok=True)
                        place.write_bytes(content)
        yield target / folders[0].relative_to(base)


