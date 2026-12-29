import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import backup as module  # noqa: E402
from backup import Backup, Restore, pick, read_backups  # noqa: E402
from project_config import ProjectConfig  # noqa: E402


class BackupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = ProjectConfig(root=self.root)
        self.file = self.root / "source" / "a.json"
        self.file.parent.mkdir()
        self.file.write_bytes(b"old\r\n")

    def backup(self, tool="test"):
        return Backup(tool, self.config, [self.file.parent])

    def restore(self, name=None):
        return Restore(self.config, pick(self.store, name))

    @property
    def store(self):
        return self.config.output_dir / "backups"

    def test_nothing_written_leaves_no_folder(self):
        self.assertEqual(self.backup().message(), "")
        self.assertFalse(self.store.exists())

    def test_restore_brings_back_the_exact_bytes_and_removes_new_files(self):
        new = self.file.parent / "new" / "b.json"
        backup = self.backup()
        backup.write(self.file, "one")
        backup.write(self.file, "two")
        backup.write(new, "new")
        restore = self.restore()
        self.assertEqual(restore.conflicts, [])
        restore.apply()
        self.assertEqual(self.file.read_bytes(), b"old\r\n")
        self.assertFalse(new.parent.exists())

    def test_deleted_file_comes_back(self):
        self.backup().delete(self.file)
        self.restore().apply()
        self.assertEqual(self.file.read_bytes(), b"old\r\n")

    def test_later_edit_is_a_conflict(self):
        self.backup().write(self.file, "script")
        self.file.write_text("by hand", encoding="utf-8")
        self.assertEqual(self.restore().conflicts, [self.file.resolve()])

    def test_a_restore_can_be_undone(self):
        self.backup().write(self.file, "script")
        undo = self.restore().apply()
        Restore(self.config, undo.folder.name).apply()
        self.assertEqual(self.file.read_text(encoding="utf-8"), "script")

    def test_default_is_the_latest_backup_not_restored(self):
        first, second = self.backup(), self.backup()
        first.write(self.file, "one")
        second.write(self.file, "two")
        self.restore().apply()
        self.assertEqual(self.file.read_text(encoding="utf-8"), "one")
        self.assertEqual(pick(self.store, None), first.folder.name)
        self.restore().apply()
        with self.assertRaises(ValueError):
            pick(self.store, None)

    def test_saved_folder_goes_back_as_a_whole(self):
        saved = self.backup(module.SAVE)
        saved.keep(self.file)
        self.file.write_text("by hand", encoding="utf-8")
        (self.file.parent / "added.json").write_text("{}", encoding="utf-8")
        restore = self.restore()
        self.assertEqual(restore.conflicts, [])
        restore.apply()
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["a.json"])

    def test_old_backups_are_pruned(self):
        self.addCleanup(setattr, module, "KEEP", module.KEEP)
        module.KEEP = 2
        for number in range(4):
            last = self.backup()
            last.write(self.file, str(number))
            last.message()
        kept = read_backups(self.store)
        self.assertEqual(len(kept), 2)
        self.assertIn(last.folder.name, kept)

    def test_command_refuses_a_conflict_unless_forced(self):
        import os
        from unittest import mock
        (self.root / "harness.json").write_text(json.dumps({"autoReload": False}), encoding="utf-8")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.backup().write(self.file, "script")
        self.file.write_text("by hand", encoding="utf-8")

        def run(*args):
            with mock.patch.object(sys, "argv", ["backup.py", *args]), mock.patch("builtins.print"):
                return module.main()

        self.assertNotEqual(run("restore", "--apply"), 0)
        self.assertEqual(self.file.read_text(encoding="utf-8"), "by hand")
        self.assertEqual(run("restore", "--apply", "--force"), 0)
        self.assertEqual(self.file.read_bytes(), b"old\r\n")


if __name__ == "__main__":
    unittest.main()
