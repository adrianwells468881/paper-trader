"""A couple of end-to-end checks for the checkout's public entry point."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name)
        self.env = {**os.environ, "PYTHONPATH": str(ROOT)}

    def command(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "papertrade", *arguments],
            cwd=self.work,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def account_command(self, *arguments):
        return self.command("--db", str(self.work / "account.sqlite3"), *arguments)

    def test_demo_leaves_no_local_portfolio_behind(self):
        result = self.command("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())
        self.assertFalse((self.work / ".papertrade").exists())
        self.assertEqual(list(self.work.glob("*.sqlite3")), [])

    def test_reinitializing_does_not_replace_an_existing_account(self):
        first = self.account_command("init", "--cash", "10000")
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.account_command("history")
        second = self.account_command("init", "--cash", "1")
        self.assertNotEqual(second.returncode, 0)
        after = self.account_command("history")
        self.assertEqual(before.returncode, 0, before.stderr)
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(before.stdout, after.stdout)


if __name__ == "__main__":
    unittest.main()
