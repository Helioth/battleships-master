"""install.sh in a home of its own: from a clone, from an archive, and alone. Installs no package."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from battleships import VERSION  # noqa: E402

ADDRESS = "https://github.com/Helioth/battleships-master.git"


class Install(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.home = self.folder / "home"
        self.home.mkdir()
        self.data = self.home / ".local" / "share"
        self.entry = self.data / "applications" / "io.github.helioth.BattleShipsMaster.desktop"
        self.copy = self.data / "battleships-master" / "game"
        # The game as it is now, in a repository that stands for GitHub
        self.source = self.folder / "source"
        self.unpack(self.source)
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "Now")

    def unpack(self, folder):
        shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns(".git", "__pycache__"))

    def git(self, *arguments):
        author = ["-c", "user.name=Test", "-c", "user.email=test@example.org"]
        subprocess.run(["git", "-C", str(self.source), *author, *arguments], check=True)

    def install(self, script, *arguments):
        environment = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.home),
            "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{self.source}.insteadOf",
            "GIT_CONFIG_VALUE_0": ADDRESS,
        }
        return subprocess.run(
            ["sh", str(script), *arguments],
            env=environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )  # fmt: skip

    def check_entry(self, folder):
        text = self.entry.read_text()
        python, program = re.search(r'^Exec="(.+)" "(.+)"$', text, re.M).groups()
        self.assertEqual(Path(program), folder / "battleships_master.py")
        self.assertTrue(Path(re.search("^Icon=(.+)$", text, re.M)[1]).is_file())
        self.assertIn("\nCategories=Game;", text)
        done = subprocess.run([python, program, "--version"], capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), f"BattleShips Master {VERSION}")

    def test_clone_stays_where_it_is(self):
        folder = self.folder / "my games" / "BattleShips"
        shutil.copytree(self.source, folder)
        for _ in range(2):
            done = self.install(folder / "install.sh")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.check_entry(folder)
        self.assertFalse(self.copy.exists())

        scores = self.data / "battleships-master" / "scores.s3db"
        scores.parent.mkdir()
        scores.write_text("scores")
        self.assertEqual(self.install(folder / "install.sh", "--uninstall").returncode, 0)
        self.assertFalse(self.entry.exists())
        self.assertTrue(scores.exists())
        self.assertTrue((folder / "battleships_master.py").exists())

    def test_archive_is_copied(self):
        folder = self.folder / "battleships-master-main"
        self.unpack(folder)
        for _ in range(2):
            done = self.install(folder / "install.sh")
            self.assertEqual(done.returncode, 0, done.stderr)
        shutil.rmtree(folder)
        self.check_entry(self.copy)
        self.assertEqual(self.install(self.copy / "install.sh").returncode, 0)
        self.check_entry(self.copy)
        self.assertEqual(self.install(self.copy / "install.sh", "--uninstall").returncode, 0)
        self.assertFalse(self.entry.exists() or self.copy.exists())

    def test_script_alone_gets_the_game(self):
        script = self.folder / "download" / "install.sh"
        script.parent.mkdir()
        shutil.copy(ROOT / "install.sh", script)
        for _ in range(2):
            done = self.install(script)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.check_entry(self.copy)
        self.assertTrue((self.copy / ".git").exists(), "it could not be updated")

    def test_what_is_refused(self):
        folder = self.folder / "100% $HOME"
        shutil.copytree(self.source, folder)
        done = self.install(folder / "install.sh")
        self.assertEqual(done.returncode, 1)
        self.assertIn("name of a folder", done.stderr)
        self.assertFalse(self.entry.exists())
        done = self.install(ROOT / "install.sh", "--everything")
        self.assertEqual(done.returncode, 1)
        self.assertIn("Unknown option", done.stderr)
        self.assertIn("--uninstall", self.install(ROOT / "install.sh", "--help").stdout)


if __name__ == "__main__":
    unittest.main()
