import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_all  # noqa: E402


class CheckAllTest(unittest.TestCase):
    def outcome(self, codes, text=""):
        """`codes`: script -> exit code."""
        with mock.patch.object(check_all, "run", side_effect=lambda name, script, *a: check_all.Result(name, codes.get(script, 0), text)), \
                mock.patch.object(check_all, "check_the_model", return_value=check_all.Result("model", 0, "")), \
                mock.patch.object(Path, "is_dir", return_value=True), mock.patch.object(sys, "argv", ["x", "A.Report", "--live"]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            return check_all.main(), out.getvalue()

    def test_the_worst_result_counts(self):
        self.assertEqual(self.outcome({})[0], 0)
        self.assertEqual(self.outcome({"check_links.py": 1})[0], 1)
        code, text = self.outcome({"check_links.py": 1, "check_data.py": 2})
        self.assertEqual(code, 2)
        self.assertIn("CHƯA CHẠY ĐƯỢC", text)

    def test_every_script_is_there(self):
        for _, script in check_all.FILES + check_all.LIVE:
            self.assertTrue((check_all.SCRIPTS / script).is_file())


if __name__ == "__main__":
    unittest.main()
